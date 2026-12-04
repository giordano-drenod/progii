from datetime import date, datetime, timezone as datetime_timezone
import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from pedidos.forms import PedidoForm
from pedidos.models import HistoricoPedido, Pedido, PedidoAnexo
from pedidos.notifications import (
    avisar_falhas_email,
    notificar_equipe_alteracao,
    notificar_solicitante_status,
    tentar_enviar_notificacao,
)
from pedidos.services import alterar_status_pedido, editar_pedido, excluir_pedido
from pedidos.storage import (
    ArmazenamentoSemEspaco,
    arquivos_novos_formulario,
    reservar_espaco_para_upload,
)

from .forms import StatusPedidoForm

logger = logging.getLogger(__name__)


def remover_arquivos(arquivos):
    falhas = 0
    for armazenamento, nome in arquivos:
        try:
            armazenamento.delete(nome)
        except OSError:
            logger.exception("Falha ao remover arquivo de solicitação.")
            falhas += 1
    return falhas


@staff_member_required
def listagem_pedidos(request):
    status_filter = request.GET.get("status", "")
    status_validos = {valor for valor, _ in Pedido.Status.choices}
    if status_filter not in status_validos:
        status_filter = ""

    contagens = dict(
        Pedido.objects.values("status")
        .annotate(total=Count("pk"))
        .values_list("status", "total")
    )
    opcoes_status = [
        {
            "valor": valor,
            "rotulo": rotulo,
            "quantidade": contagens.get(valor, 0),
        }
        for valor, rotulo in Pedido.Status.choices
    ]

    pedidos = Pedido.objects.all()
    if status_filter:
        pedidos = pedidos.filter(status=status_filter)

    paginator = Paginator(pedidos, 25)
    pagina = paginator.get_page(request.GET.get("page"))
    template = "gestao/listagem_pedidos.html"
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        template = "gestao/_conteudo_listagem.html"

    return render(
        request,
        template,
        {
            "pagina": pagina,
            "page_numbers": paginator.get_elided_page_range(pagina.number),
            "ellipsis": Paginator.ELLIPSIS,
            "status_filter": status_filter,
            "opcoes_status": opcoes_status,
            "total_pedidos": sum(contagens.values()),
        },
    )


def _somar_intervalo_execucao(duracoes, inicio, fim):
    cursor = inicio.astimezone(datetime_timezone.utc)
    fim = fim.astimezone(datetime_timezone.utc)

    while cursor < fim:
        mes_local = timezone.localtime(cursor)
        if mes_local.month == 12:
            proximo_mes_local = datetime(
                mes_local.year + 1,
                1,
                1,
                tzinfo=mes_local.tzinfo,
            )
        else:
            proximo_mes_local = datetime(
                mes_local.year,
                mes_local.month + 1,
                1,
                tzinfo=mes_local.tzinfo,
            )
        fim_intervalo = min(
            fim,
            proximo_mes_local.astimezone(datetime_timezone.utc),
        )
        chave = (mes_local.year, mes_local.month)
        duracoes[chave] = duracoes.get(chave, 0) + (
            fim_intervalo - cursor
        ).total_seconds()
        cursor = fim_intervalo


def _duracoes_execucao_por_mes(agora):
    duracoes = {}
    inicios = {}

    eventos = HistoricoPedido.objects.order_by(
        "pedido_id",
        "alterado_em",
        "pk",
    ).values(
        "pedido_id",
        "status_anterior",
        "novo_status",
        "alterado_em",
    )
    for evento in eventos:
        pedido_id = evento["pedido_id"]
        anterior = evento["status_anterior"]
        novo = evento["novo_status"]

        if anterior == Pedido.Status.EM_EXECUCAO and novo != anterior:
            inicio = inicios.pop(pedido_id, None)
            if inicio and evento["alterado_em"] > inicio:
                _somar_intervalo_execucao(
                    duracoes,
                    inicio,
                    evento["alterado_em"],
                )
        elif novo == Pedido.Status.EM_EXECUCAO:
            inicios.setdefault(pedido_id, evento["alterado_em"])

    pedidos_em_execucao = set(
        Pedido.objects.filter(status=Pedido.Status.EM_EXECUCAO)
        .values_list("pk", flat=True)
    )
    for pedido_id, inicio in inicios.items():
        if pedido_id in pedidos_em_execucao and agora > inicio:
            _somar_intervalo_execucao(duracoes, inicio, agora)

    return duracoes


def _estatisticas_mensais():
    agora = timezone.now()
    pedidos_por_mes = {}
    conclusoes_por_mes = {}
    problemas_por_mes = {}
    pedidos_mensais = (
        Pedido.objects.annotate(mes=TruncMonth("enviado_em"))
        .values("mes")
        .annotate(
            pedidos=Count("pk"),
            concluidos=Count("pk", filter=Q(status=Pedido.Status.CONCLUIDO)),
            problemas=Count("pk", filter=Q(status=Pedido.Status.PROBLEMA)),
        )
        .order_by("mes")
    )
    for item in pedidos_mensais:
        chave = (item["mes"].year, item["mes"].month)
        pedidos_por_mes[chave] = item["pedidos"]
        conclusoes_por_mes[chave] = item["concluidos"]
        problemas_por_mes[chave] = item["problemas"]

    duracoes_execucao = _duracoes_execucao_por_mes(agora)

    meses_com_dados = (
        set(pedidos_por_mes)
        | set(conclusoes_por_mes)
        | set(problemas_por_mes)
        | set(duracoes_execucao)
    )
    if not meses_com_dados:
        return []

    mes_atual = timezone.localdate().replace(day=1)
    primeiro_mes = min(meses_com_dados)
    ultimo_mes = (mes_atual.year, mes_atual.month)
    mes_ano, mes_numero = primeiro_mes
    maior_conclusao = max(conclusoes_por_mes.values(), default=0)
    estatisticas = []

    while (mes_ano, mes_numero) <= ultimo_mes:
        chave = (mes_ano, mes_numero)
        pedidos = pedidos_por_mes.get(chave, 0)
        concluidos = conclusoes_por_mes.get(chave, 0)
        problemas = problemas_por_mes.get(chave, 0)
        horas_execucao = duracoes_execucao.get(chave, 0) / 3600
        estatisticas.append(
            {
                "mes": date(mes_ano, mes_numero, 1),
                "pedidos": pedidos,
                "concluidos": concluidos,
                "problemas": problemas,
                "horas_execucao": round(horas_execucao, 1),
                "energia_minima_kwh": round(horas_execucao * 0.1, 2),
                "energia_aproximada_kwh": round(horas_execucao * 0.175, 2),
                "energia_maxima_kwh": round(horas_execucao * 0.25, 2),
                "potencia_media_aproximada_w": 175,
                "taxa_sucesso": round(concluidos / pedidos * 100, 1)
                if pedidos
                else 0.0,
                "altura_barra": round(concluidos / maior_conclusao * 100, 1)
                if maior_conclusao
                else 0,
            }
        )

        if mes_numero == 12:
            mes_ano += 1
            mes_numero = 1
        else:
            mes_numero += 1

    return estatisticas


@staff_member_required
def estatisticas_pedidos(request):
    estatisticas = _estatisticas_mensais()
    return render(
        request,
        "gestao/estatisticas.html",
        {
            "estatisticas": estatisticas,
            "tem_estatisticas": any(
                item["pedidos"] or item["concluidos"] or item["problemas"]
                for item in estatisticas
            ),
        },
    )


@staff_member_required
def detalhe_pedido(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)

    if request.method == "POST":
        formulario = StatusPedidoForm(request.POST, pedido=pedido)
        if formulario.is_valid():
            try:
                pedido, status_alterado = alterar_status_pedido(
                    pedido=pedido,
                    novo_status=formulario.cleaned_data["status"],
                    observacao=formulario.cleaned_data["observacao"],
                    administrador=request.user,
                )
            except ValidationError as erro:
                formulario.add_error(None, erro)
                pedido.refresh_from_db()
                formulario.fields["status"].initial = pedido.status
            else:
                mensagem = (
                    "Estado atualizado e histórico registrado."
                    if status_alterado
                    else "Observação registrada no histórico."
                )
                messages.success(request, mensagem)
                link_administrativo = reverse(
                    "gestao:detalhe",
                    kwargs={"protocolo": pedido.protocolo},
                )
                notificacoes = [
                    (
                        notificar_equipe_alteracao,
                        (
                            pedido,
                            "O estado da solicitação foi atualizado pela equipe.",
                            link_administrativo,
                        ),
                    )
                ]
                if status_alterado:
                    notificacoes.append(
                        (
                            notificar_solicitante_status,
                            (
                                pedido,
                                formulario.cleaned_data["observacao"],
                            ),
                        )
                    )
                falhas = sum(
                    not tentar_enviar_notificacao(enviador, *argumentos)
                    for enviador, argumentos in notificacoes
                )
                avisar_falhas_email(request, falhas)
                return redirect("gestao:detalhe", protocolo=pedido.protocolo)
    else:
        formulario = StatusPedidoForm(pedido=pedido)

    historico = pedido.historico.select_related("administrador").order_by(
        "-alterado_em"
    )
    return render(
        request,
        "gestao/detalhe_pedido.html",
        {
            "pedido": pedido,
            "formulario": formulario,
            "historico": historico,
        },
    )


@staff_member_required
def baixar_modelo(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    if not pedido.arquivo_stl:
        return HttpResponse(
            "O arquivo foi removido pela política de espaço.",
            status=410,
        )
    return FileResponse(pedido.arquivo_stl.open("rb"), as_attachment=True)


@staff_member_required
def baixar_anexo(request, protocolo, anexo_id):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    anexo = get_object_or_404(PedidoAnexo, pedido=pedido, pk=anexo_id)
    if not anexo.arquivo:
        return HttpResponse(
            "O arquivo foi removido pela política de espaço.",
            status=410,
        )
    return FileResponse(anexo.arquivo.open("rb"), as_attachment=True)


@staff_member_required
def editar_pedido_view(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    if request.method == "POST":
        formulario = PedidoForm(request.POST, request.FILES, instance=pedido)
        if formulario.is_valid():
            houve_alteracoes = bool(formulario.changed_data)
            try:
                arquivos_novos = arquivos_novos_formulario(formulario)
                if arquivos_novos:
                    with reservar_espaco_para_upload(arquivos_novos):
                        pedido, arquivos_removidos = editar_pedido(formulario)
                else:
                    pedido, arquivos_removidos = editar_pedido(formulario)
            except ValidationError as erro:
                formulario.add_error(None, erro)
            except ArmazenamentoSemEspaco as erro:
                formulario.add_error(None, str(erro))
            else:
                falhas_arquivos = remover_arquivos(arquivos_removidos)
                messages.success(request, "Solicitação atualizada.")
                if houve_alteracoes:
                    link_administrativo = reverse(
                        "gestao:detalhe",
                        kwargs={"protocolo": pedido.protocolo},
                    )
                    if not tentar_enviar_notificacao(
                        notificar_equipe_alteracao,
                        pedido,
                        "Os dados da solicitação foram alterados pela equipe.",
                        link_administrativo,
                    ):
                        avisar_falhas_email(request, 1)
                if falhas_arquivos:
                    messages.warning(
                        request,
                        f"A solicitação foi atualizada, mas {falhas_arquivos} arquivo(s) antigo(s) "
                        "não puderam ser removidos.",
                    )
                return redirect("gestao:detalhe", protocolo=pedido.protocolo)
    else:
        formulario = PedidoForm(instance=pedido)

    return render(
        request,
        "gestao/editar_pedido.html",
        {"pedido": pedido, "formulario": formulario},
    )


@staff_member_required
def excluir_pedido_view(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    if request.method == "POST":
        arquivos_removidos = excluir_pedido(pedido)
        falhas_arquivos = remover_arquivos(arquivos_removidos)
        if not tentar_enviar_notificacao(
            notificar_equipe_alteracao,
            pedido,
            "A solicitação foi excluída pela equipe.",
            reverse("gestao:listagem"),
        ):
            avisar_falhas_email(request, 1)
        messages.success(
            request,
            "Solicitação e arquivos associados excluídos.",
        )
        if falhas_arquivos:
            messages.warning(
                request,
                f"{falhas_arquivos} arquivo(s) não puderam ser removidos "
                "do armazenamento.",
            )
        return redirect("gestao:listagem")

    return render(
        request,
        "gestao/confirmar_exclusao.html",
        {"pedido": pedido},
    )
