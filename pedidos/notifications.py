import logging
import smtplib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.mail import BadHeaderError, send_mail
from django.core.validators import validate_email

logger = logging.getLogger(__name__)

ERROS_ENVIO_EMAIL = (
    BadHeaderError,
    ImproperlyConfigured,
    OSError,
    smtplib.SMTPException,
    ValidationError,
)


def _enviar_email(destinatarios, assunto, mensagem):
    if not destinatarios:
        return False
    return (
        send_mail(
            assunto,
            mensagem,
            settings.DEFAULT_FROM_EMAIL,
            destinatarios,
            fail_silently=False,
        )
        > 0
    )


def _destinatarios_equipe():
    configurados = [
        email.strip()
        for email in getattr(settings, "ADMIN_NOTIFICATION_EMAIL", "").split(",")
        if email.strip()
    ]
    if configurados:
        for email in configurados:
            validate_email(email)
        return list(dict.fromkeys(configurados))

    Usuario = get_user_model()
    destinatarios = []
    for username, email in Usuario.objects.filter(
        is_active=True, is_staff=True
    ).values_list("username", "email"):
        endereco = email.strip() or username.strip()
        try:
            validate_email(endereco)
        except ValidationError:
            continue
        destinatarios.append(endereco)

    return list(dict.fromkeys(destinatarios))


def enviar_confirmacao_solicitante(pedido, codigo_autorizacao):
    mensagem = (
        "Sua solicitação de impressão 3D foi recebida.\n\n"
        f"Protocolo: {pedido.protocolo}\n"
        f"Estado inicial: {pedido.get_status_display()}\n"
        f"Código de autorização: {codigo_autorizacao}\n\n"
        "Guarde este código. Ele será necessário para solicitar alterações "
        "na sua solicitação. Não o compartilhe."
    )
    return _enviar_email(
        [pedido.email],
        f"Solicitação recebida — {pedido.protocolo}",
        mensagem,
    )


def notificar_equipe_novo_pedido(pedido, link_administrativo):
    mensagem = (
        "Uma nova solicitação de impressão 3D foi recebida.\n\n"
        f"Protocolo: {pedido.protocolo}\n"
        f"Matrícula: {pedido.matricula}\n"
        f"E-mail: {pedido.email}\n"
        f"Disciplina: {pedido.disciplina}\n"
        f"Estado: {pedido.get_status_display()}\n"
        f"Detalhes: {link_administrativo}"
    )
    return _enviar_email(
        _destinatarios_equipe(),
        f"Nova solicitação — {pedido.protocolo}",
        mensagem,
    )


def notificar_solicitante_status(pedido, observacao):
    mensagem = (
        "O estado da sua solicitação de impressão 3D foi atualizado.\n\n"
        f"Protocolo: {pedido.protocolo}\n"
        f"Novo estado: {pedido.get_status_display()}"
    )
    if observacao:
        mensagem += f"\nObservação: {observacao}"
    return _enviar_email(
        [pedido.email],
        f"Atualização da solicitação — {pedido.protocolo}",
        mensagem,
    )


def notificar_equipe_alteracao(pedido, descricao, link_administrativo):
    mensagem = (
        f"{descricao}\n\n"
        f"Protocolo: {pedido.protocolo}\n"
        f"Matrícula: {pedido.matricula}\n"
        f"E-mail do solicitante: {pedido.email}\n"
        f"Estado atual: {pedido.get_status_display()}\n"
        f"Detalhes: {link_administrativo}"
    )
    return _enviar_email(
        _destinatarios_equipe(),
        f"Solicitação alterada — {pedido.protocolo}",
        mensagem,
    )


def tentar_enviar_notificacao(enviador, *args):
    try:
        enviado = enviador(*args)
    except ERROS_ENVIO_EMAIL:
        logger.exception("Falha ao enviar notificação por e-mail.")
        return False

    if not enviado:
        logger.warning(
            "Notificação por e-mail não enviada; confira o backend e os destinatários."
        )
    return enviado


def avisar_falhas_email(request, falhas):
    if falhas:
        messages.warning(
            request,
            f"A operação foi concluída, mas {falhas} notificação(ões) por e-mail "
            "não puderam ser enviadas. Verifique a configuração e os destinatários.",
        )
