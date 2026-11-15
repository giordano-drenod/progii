import secrets

from django.contrib.auth.hashers import make_password
from django.db import transaction

from .models import HistoricoPedido, Pedido, PedidoAnexo


def gerar_codigo_autorizacao():
    return secrets.token_urlsafe(9)


@transaction.atomic
def criar_pedido(formulario, codigo_autorizacao):
    pedido = formulario.save(commit=False)
    pedido.nome_arquivo_original = formulario.cleaned_data["arquivo_stl"].name
    pedido.codigo_autorizacao_hash = make_password(codigo_autorizacao)
    pedido.status = Pedido.Status.AGUARDANDO
    pedido.save()

    for foto in formulario.cleaned_data["fotos"]:
        PedidoAnexo.objects.create(pedido=pedido, arquivo=foto)

    HistoricoPedido.objects.create(
        pedido=pedido,
        status_anterior="",
        novo_status=Pedido.Status.AGUARDANDO,
        observacao="Solicitação cadastrada.",
    )
    return pedido
