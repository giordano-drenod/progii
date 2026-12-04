import hashlib
import logging
import time

from django.contrib import messages
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from .forms import CodigoPedidoForm, PedidoForm
from .models import Pedido
from .notifications import (
    avisar_falhas_email,
    enviar_confirmacao_solicitante,
    notificar_equipe_alteracao,
    notificar_equipe_novo_pedido,
    tentar_enviar_notificacao,
)
from .services import (
    criar_pedido,
    editar_pedido,
    indice_codigo_autorizacao,
)
from .storage import (
    ArmazenamentoSemEspaco,
    arquivos_novos_formulario,
    reservar_espaco_para_upload,
)

logger = logging.getLogger(__name__)

CHAVE_SESSAO_EDICAO = "pedido_autorizado_edicao"
TEMPO_AUTORIZACAO_EDICAO = 15 * 60
LIMITE_TENTATIVAS_CODIGO = 10
JANELA_TENTATIVAS_CODIGO = 15 * 60


def _registrar_tentativa_codigo(request):
    endereco = request.META.get("REMOTE_ADDR", "desconhecido")
    identificador = hashlib.sha256(endereco.encode("utf-8")).hexdigest()
    chave = f"pedidos:validacao-codigo:{identificador}"

    if cache.add(chave, 1, timeout=JANELA_TENTATIVAS_CODIGO):
        tentativas = 1
    else:
        try:
            tentativas = cache.incr(chave)
        except ValueError:
            cache.set(
                chave,
                1,
                timeout=JANELA_TENTATIVAS_CODIGO,
            )
            tentativas = 1

    return tentativas > LIMITE_TENTATIVAS_CODIGO


def _pedido_autorizado(request, pedido):
    autorizacao = request.session.get(CHAVE_SESSAO_EDICAO, {})
    if (
        autorizacao.get("protocolo") != str(pedido.protocolo)
        or autorizacao.get("expira_em", 0) <= time.time()
    ):
        request.session.pop(CHAVE_SESSAO_EDICAO, None)
        return False
    return True


def _pedido_editavel(pedido):
    return pedido.status in {
        Pedido.Status.AGUARDANDO,
        Pedido.Status.PROBLEMA,
    }


def _pedido_por_codigo(codigo):
    pedido = Pedido.objects.filter(
        codigo_autorizacao_indice=indice_codigo_autorizacao(codigo)
    ).first()
    if pedido is None or not check_password(
        codigo,
        pedido.codigo_autorizacao_hash,
    ):
        return None
    return pedido


def cadastrar(request):
    if request.method == "POST":
        formulario = PedidoForm(request.POST, request.FILES)
        if formulario.is_valid():
            try:
                with reservar_espaco_para_upload(
                    arquivos_novos_formulario(formulario)
                ):
                    pedido, codigo = criar_pedido(formulario)
            except ArmazenamentoSemEspaco as erro:
                formulario.add_error(None, str(erro))
            else:
                link_administrativo = reverse(
                    "gestao:detalhe",
                    kwargs={"protocolo": pedido.protocolo},
                )
                notificacoes_enviadas = (
                    tentar_enviar_notificacao(
                        enviar_confirmacao_solicitante,
                        pedido,
                        codigo,
                    ),
                    tentar_enviar_notificacao(
                        notificar_equipe_novo_pedido,
                        pedido,
                        link_administrativo,
                    ),
                )
                avisar_falhas_email(
                    request,
                    notificacoes_enviadas.count(False),
                )
                request.session["confirmacao_pedido"] = {
                    "protocolo": str(pedido.protocolo),
                    "codigo": codigo,
                    "email_enviado": notificacoes_enviadas[0],
                }
                return redirect("pedidos:sucesso")
    else:
        formulario = PedidoForm()

    return render(request, "pedidos/cadastro.html", {"form": formulario})


@never_cache
def sucesso(request):
    confirmacao = request.session.pop("confirmacao_pedido", None)
    if confirmacao is None:
        return HttpResponse(
            "Esta confirmação já foi exibida ou expirou. "
            "O código de autorização não pode ser recuperado nesta página.",
            status=410,
        )
    return render(
        request,
        "pedidos/sucesso.html",
        {
            "protocolo": confirmacao["protocolo"],
            "codigo": confirmacao["codigo"],
            "email_enviado": confirmacao["email_enviado"],
            "email_console": (
                settings.EMAIL_BACKEND
                == "django.core.mail.backends.console.EmailBackend"
            ),
        },
    )


def _formulario_codigo(request):
    formulario = CodigoPedidoForm(request.POST if request.method == "POST" else None)
    if request.method == "POST":
        if _registrar_tentativa_codigo(request):
            formulario.add_error(
                None,
                "Limite de tentativas atingido. Tente novamente em 15 minutos.",
            )
        elif formulario.is_valid():
            return formulario, _pedido_por_codigo(
                formulario.cleaned_data["codigo_autorizacao"]
            )
    return formulario, None


@never_cache
def verificar_status_pedido(request):
    formulario, pedido = _formulario_codigo(request)
    if request.method == "POST" and formulario.is_valid() and pedido is None:
        formulario.add_error(
            None,
            "Não foi possível localizar um pedido com esse código.",
        )
    return render(
        request,
        "pedidos/verificar_status.html",
        {"formulario": formulario, "pedido": pedido},
    )


def autorizar_edicao(request):
    if request.method == "POST":
        formulario = CodigoPedidoForm(request.POST)
        if _registrar_tentativa_codigo(request):
            formulario.add_error(
                None,
                "Limite de tentativas atingido. Tente novamente em 15 minutos.",
            )
        elif formulario.is_valid():
            pedido = _pedido_por_codigo(
                formulario.cleaned_data["codigo_autorizacao"]
            )
            if pedido is None:
                formulario.add_error(
                    None,
                    "Não foi possível validar o código informado.",
                )
            elif not _pedido_editavel(pedido):
                formulario.add_error(
                    None,
                    "Esta solicitação não está disponível para edição.",
                )
            else:
                request.session[CHAVE_SESSAO_EDICAO] = {
                    "protocolo": str(pedido.protocolo),
                    "expira_em": time.time() + TEMPO_AUTORIZACAO_EDICAO,
                }
                return redirect(
                    "pedidos:editar",
                    protocolo=pedido.protocolo,
                )
    else:
        formulario = CodigoPedidoForm()

    return render(
        request,
        "pedidos/autorizar_edicao.html",
        {"formulario": formulario},
    )


def editar_solicitacao(request, protocolo):
    pedido = get_object_or_404(Pedido, protocolo=protocolo)
    if not _pedido_autorizado(request, pedido):
        messages.error(
            request,
            "Informe o código de autorização para editar.",
        )
        return redirect("pedidos:autorizar_edicao")

    if not _pedido_editavel(pedido):
        request.session.pop(CHAVE_SESSAO_EDICAO, None)
        messages.error(request, "Esta solicitação não está disponível para edição.")
        return redirect("pedidos:cadastro")

    if request.method == "POST":
        formulario = PedidoForm(request.POST, request.FILES, instance=pedido)
        if formulario.is_valid():
            houve_alteracoes = bool(formulario.changed_data)
            try:
                arquivos_novos = arquivos_novos_formulario(formulario)
                if arquivos_novos:
                    with reservar_espaco_para_upload(arquivos_novos):
                        pedido, arquivos_removidos = editar_pedido(
                            formulario,
                            retornar_aguardando=True,
                        )
                else:
                    pedido, arquivos_removidos = editar_pedido(
                        formulario,
                        retornar_aguardando=True,
                    )
            except ValidationError as erro:
                formulario.add_error(None, erro)
            except ArmazenamentoSemEspaco as erro:
                formulario.add_error(None, str(erro))
            else:
                for armazenamento, nome in arquivos_removidos:
                    try:
                        armazenamento.delete(nome)
                    except OSError:
                        logger.exception(
                            "Falha ao remover arquivo substituído pelo solicitante."
                        )
                        messages.warning(
                            request,
                            "A solicitação foi atualizada, mas um arquivo anterior "
                            "não pôde ser removido.",
                        )
                request.session.pop(CHAVE_SESSAO_EDICAO, None)
                messages.success(request, "Solicitação atualizada.")
                if houve_alteracoes:
                    link_administrativo = reverse(
                        "gestao:detalhe",
                        kwargs={"protocolo": pedido.protocolo},
                    )
                    if not tentar_enviar_notificacao(
                        notificar_equipe_alteracao,
                        pedido,
                        "Os dados da solicitação foram alterados pelo solicitante.",
                        link_administrativo,
                    ):
                        avisar_falhas_email(request, 1)
                return redirect("pedidos:cadastro")
    else:
        formulario = PedidoForm(instance=pedido)

    return render(
        request,
        "pedidos/editar_solicitacao.html",
        {"pedido": pedido, "formulario": formulario},
    )
