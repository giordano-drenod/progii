import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render

from pedidos.forms import PedidoForm
from pedidos.models import Pedido, PedidoAnexo
from pedidos.services import alterar_status_pedido, editar_pedido, excluir_pedido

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


@staff_member_required
def detalhe_pedido(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)

    if request.method == "POST":
        formulario = StatusPedidoForm(request.POST, pedido=pedido)
        if formulario.is_valid():
            try:
                _, status_alterado = alterar_status_pedido(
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
    return FileResponse(pedido.arquivo_stl.open("rb"), as_attachment=True)


@staff_member_required
def baixar_anexo(request, protocolo, anexo_id):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    anexo = get_object_or_404(PedidoAnexo, pedido=pedido, pk=anexo_id)
    return FileResponse(anexo.arquivo.open("rb"), as_attachment=True)


@staff_member_required
def editar_pedido_view(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    if request.method == "POST":
        formulario = PedidoForm(request.POST, request.FILES, instance=pedido)
        if formulario.is_valid():
            pedido, arquivos_removidos = editar_pedido(formulario)
            falhas = remover_arquivos(arquivos_removidos)
            messages.success(request, "Solicitação atualizada.")
            if falhas:
                messages.warning(
                    request,
                    f"A solicitação foi atualizada, mas {falhas} arquivo(s) antigo(s) "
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
        falhas = remover_arquivos(arquivos_removidos)
        messages.success(
            request,
            "Solicitação e arquivos associados excluídos.",
        )
        if falhas:
            messages.warning(
                request,
                f"{falhas} arquivo(s) não puderam ser removidos do armazenamento.",
            )
        return redirect("gestao:listagem")

    return render(
        request,
        "gestao/confirmar_exclusao.html",
        {"pedido": pedido},
    )
