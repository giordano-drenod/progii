from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from .forms import PedidoForm
from .services import criar_pedido, gerar_codigo_autorizacao


def cadastrar(request):
    if request.method == "POST":
        formulario = PedidoForm(request.POST, request.FILES)
        if formulario.is_valid():
            codigo = gerar_codigo_autorizacao()
            pedido = criar_pedido(formulario, codigo)
            request.session["confirmacao_pedido"] = {
                "protocolo": str(pedido.protocolo),
                "codigo": codigo,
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
        {"protocolo": confirmacao["protocolo"], "codigo": confirmacao["codigo"]},
    )
