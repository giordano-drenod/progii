from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from .forms import PedidoForm
from .notifications import (
    avisar_falhas_email,
    enviar_confirmacao_solicitante,
    notificar_equipe_novo_pedido,
    tentar_enviar_notificacao,
)
from .services import criar_pedido, gerar_codigo_autorizacao


def cadastrar(request):
    if request.method == "POST":
        formulario = PedidoForm(request.POST, request.FILES)
        if formulario.is_valid():
            codigo = gerar_codigo_autorizacao()
            pedido = criar_pedido(formulario, codigo)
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
