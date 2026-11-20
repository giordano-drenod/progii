import secrets

from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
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


@transaction.atomic
def alterar_status_pedido(pedido, novo_status, observacao, administrador):
    status_validos = {valor for valor, _ in Pedido.Status.choices}
    if novo_status not in status_validos:
        raise ValidationError("Selecione um estado válido.")

    pedido_atual = Pedido.objects.select_for_update().get(pk=pedido.pk)
    status_anterior = pedido_atual.status
    observacao = observacao.strip()

    if status_anterior == novo_status and not observacao:
        raise ValidationError(
            "Escolha outro estado ou informe uma observação para o histórico."
        )

    if status_anterior != novo_status:
        pedido_atual.status = novo_status
        pedido_atual.save(update_fields=["status", "atualizado_em"])

    HistoricoPedido.objects.create(
        pedido=pedido_atual,
        status_anterior=status_anterior,
        novo_status=novo_status,
        observacao=observacao,
        administrador=administrador,
    )
    return pedido_atual, status_anterior != novo_status


@transaction.atomic
def editar_pedido(formulario):
    instancia_formulario = formulario.save(commit=False)
    pedido = Pedido.objects.select_for_update().get(pk=instancia_formulario.pk)
    arquivos_removidos = []

    if "arquivo_stl" in formulario.changed_data and pedido.arquivo_stl.name:
        arquivos_removidos.append(
            (pedido.arquivo_stl.storage, pedido.arquivo_stl.name)
        )

    for campo in formulario.Meta.fields:
        setattr(pedido, campo, getattr(instancia_formulario, campo))

    if "arquivo_stl" in formulario.changed_data:
        pedido.nome_arquivo_original = formulario.cleaned_data["arquivo_stl"].name

    pedido.save()
    for foto in formulario.cleaned_data["fotos"]:
        PedidoAnexo.objects.create(pedido=pedido, arquivo=foto)

    return pedido, arquivos_removidos


@transaction.atomic
def excluir_pedido(pedido):
    pedido = Pedido.objects.select_for_update().get(pk=pedido.pk)
    arquivos_removidos = []

    if pedido.arquivo_stl.name:
        arquivos_removidos.append((pedido.arquivo_stl.storage, pedido.arquivo_stl.name))
    arquivos_removidos.extend(
        (anexo.arquivo.storage, anexo.arquivo.name)
        for anexo in pedido.anexos.all()
        if anexo.arquivo.name
    )

    pedido.delete()
    return arquivos_removidos
