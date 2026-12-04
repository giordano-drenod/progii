import hashlib
import secrets

from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import HistoricoPedido, Pedido, PedidoAnexo


def gerar_codigo_autorizacao():
    return secrets.token_urlsafe(9)


def indice_codigo_autorizacao(codigo):
    return hashlib.sha256(codigo.encode("utf-8")).hexdigest()


@transaction.atomic
def criar_pedido(formulario):
    pedido = formulario.save(commit=False)
    pedido.nome_arquivo_original = formulario.cleaned_data["arquivo_stl"].name
    pedido.status = Pedido.Status.AGUARDANDO

    for _ in range(5):
        codigo_autorizacao = gerar_codigo_autorizacao()
        indice_codigo = indice_codigo_autorizacao(codigo_autorizacao)
        pedido.codigo_autorizacao_hash = make_password(codigo_autorizacao)
        pedido.codigo_autorizacao_indice = indice_codigo
        try:
            with transaction.atomic():
                pedido.save()
        except IntegrityError:
            if Pedido.objects.filter(codigo_autorizacao_indice=indice_codigo).exists():
                continue
            raise
        break
    else:
        raise RuntimeError("Não foi possível gerar um código de autorização único.")

    for foto in formulario.cleaned_data["fotos"]:
        PedidoAnexo.objects.create(pedido=pedido, arquivo=foto)

    HistoricoPedido.objects.create(
        pedido=pedido,
        status_anterior="",
        novo_status=Pedido.Status.AGUARDANDO,
        observacao="Solicitação cadastrada.",
    )
    return pedido, codigo_autorizacao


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
def editar_pedido(formulario, retornar_aguardando=False):
    instancia_formulario = formulario.save(commit=False)
    pedido = Pedido.objects.select_for_update().get(pk=instancia_formulario.pk)
    arquivos_removidos = []

    if retornar_aguardando and pedido.status not in {
        Pedido.Status.AGUARDANDO,
        Pedido.Status.PROBLEMA,
    }:
        raise ValidationError(
            "Esta solicitação não pode mais ser editada pelo solicitante."
        )

    if "arquivo_stl" in formulario.changed_data and pedido.arquivo_stl.name:
        arquivos_removidos.append(
            (pedido.arquivo_stl.storage, pedido.arquivo_stl.name)
        )

    status_anterior = pedido.status
    for campo in formulario.Meta.fields:
        setattr(pedido, campo, getattr(instancia_formulario, campo))

    if "arquivo_stl" in formulario.changed_data:
        pedido.nome_arquivo_original = formulario.cleaned_data["arquivo_stl"].name

    if retornar_aguardando and status_anterior == Pedido.Status.PROBLEMA:
        pedido.status = Pedido.Status.AGUARDANDO

    pedido.save()
    for foto in formulario.cleaned_data["fotos"]:
        PedidoAnexo.objects.create(pedido=pedido, arquivo=foto)

    if pedido.status != status_anterior:
        HistoricoPedido.objects.create(
            pedido=pedido,
            status_anterior=status_anterior,
            novo_status=pedido.status,
            observacao="O solicitante editou a solicitação com problema.",
        )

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
