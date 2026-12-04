import base64
from datetime import datetime
from pathlib import Path
from smtplib import SMTPException
import tempfile
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.contrib.auth.hashers import make_password
from django.core.cache import cache
from django.core import mail
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import (
    EstadoLimpezaArmazenamento,
    HistoricoPedido,
    Pedido,
    PedidoAnexo,
)
from .storage import (
    MIB,
    reservar_espaco_para_upload,
    verificar_limpeza_armazenamento,
)
from .services import indice_codigo_autorizacao


STL_VALIDO = b"""solid teste
facet normal 0 0 1
outer loop
vertex 0 0 0
vertex 1 0 0
vertex 0 1 0
endloop
endfacet
endsolid teste
"""
PNG_VALIDO = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/r4UAAAAASUVORK5CYII="
)


class CadastroPedidoTests(TestCase):
    def setUp(self):
        self.diretorio_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.diretorio_media.cleanup)
        configuracoes = self.settings(
            BASE_DIR=self.diretorio_media.name,
            MEDIA_ROOT=self.diretorio_media.name,
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            ADMIN_NOTIFICATION_EMAIL="admin@example.edu",
        )
        configuracoes.enable()
        self.addCleanup(configuracoes.disable)
        mail.outbox = []

    def dados_validos(self):
        return {
            "arquivo_stl": SimpleUploadedFile(
                "peca.stl", STL_VALIDO, content_type="application/octet-stream"
            ),
            "quantidade": "2",
            "matricula": "20261234",
            "email": "aluno@example.edu",
            "telefone": "",
            "dimensao_x": "12.5",
            "dimensao_y": "",
            "dimensao_z": "",
            "disciplina": "Prototipagem",
            "descricao": "Peça para atividade da disciplina.",
            "cor_preferida": "",
            "link_video": "",
        }

    def test_cadastra_pedido_e_exibe_codigo_uma_unica_vez(self):
        resposta = self.client.post("/", data=self.dados_validos())

        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(resposta.url, "/sucesso/")
        pedido = Pedido.objects.get()
        self.assertEqual(pedido.status, Pedido.Status.AGUARDANDO)
        self.assertEqual(pedido.nome_arquivo_original, "peca.stl")
        self.assertTrue(pedido.arquivo_stl.name.startswith("pedidos/"))
        self.assertEqual(Path(pedido.arquivo_stl.path).read_bytes(), STL_VALIDO)
        self.assertTrue(pedido.arquivo_stl.url.startswith("/media/"))
        self.assertEqual(HistoricoPedido.objects.count(), 1)

        codigo = self.client.get(resposta.url).context["codigo"]
        pedido.refresh_from_db()
        self.assertTrue(check_password(codigo, pedido.codigo_autorizacao_hash))
        self.assertEqual(
            pedido.codigo_autorizacao_indice,
            indice_codigo_autorizacao(codigo),
        )
        self.assertNotIn(codigo, pedido.codigo_autorizacao_hash)

        segunda_confirmacao = self.client.get(resposta.url)
        self.assertEqual(segunda_confirmacao.status_code, 410)
        self.assertNotContains(segunda_confirmacao, codigo, status_code=410)

    def test_regenera_codigo_que_ja_pertence_a_outro_pedido(self):
        codigo_existente = "codigo-repetido"
        Pedido.objects.create(
            matricula="20260000",
            email="anterior@example.edu",
            arquivo_stl="",
            nome_arquivo_original="anterior.stl",
            quantidade=1,
            dimensao_x="1.00",
            disciplina="Prototipagem",
            descricao="Solicitação anterior.",
            codigo_autorizacao_hash=make_password(codigo_existente),
            codigo_autorizacao_indice=indice_codigo_autorizacao(codigo_existente),
        )

        with patch(
            "pedidos.services.gerar_codigo_autorizacao",
            side_effect=[codigo_existente, "codigo-novo"],
        ):
            resposta = self.client.post("/", data=self.dados_validos())

        self.assertEqual(resposta.status_code, 302)
        codigo_novo = self.client.get(resposta.url).context["codigo"]
        self.assertEqual(codigo_novo, "codigo-novo")
        self.assertEqual(Pedido.objects.count(), 2)
        self.assertEqual(
            Pedido.objects.filter(
                codigo_autorizacao_indice=indice_codigo_autorizacao(codigo_existente)
            ).count(),
            1,
        )

    def test_envia_confirmacao_com_codigo_apenas_ao_solicitante(self):
        mail.outbox = []
        get_user_model().objects.create_user(
            username="admin@example.edu",
            is_staff=True,
        )

        with self.settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            ADMIN_NOTIFICATION_EMAIL="",
        ):
            resposta = self.client.post("/", data=self.dados_validos())
            pagina_sucesso = self.client.get(resposta.url)

        self.assertEqual(len(mail.outbox), 2)
        email_solicitante = next(
            email for email in mail.outbox if "aluno@example.edu" in email.to
        )
        email_equipe = next(
            email for email in mail.outbox if "admin@example.edu" in email.to
        )
        codigo = pagina_sucesso.context["codigo"]
        self.assertIn(codigo, email_solicitante.body)
        self.assertNotIn(codigo, email_equipe.body)
        self.assertContains(pagina_sucesso, "Enviamos o protocolo")

    def test_falha_de_email_nao_descarta_pedido_e_exibe_aviso(self):
        get_user_model().objects.create_user(
            username="admin@example.edu",
            is_staff=True,
        )

        with patch(
            "pedidos.notifications.send_mail",
            side_effect=SMTPException("serviço indisponível"),
        ):
            with self.assertLogs("pedidos.notifications", level="ERROR"):
                resposta = self.client.post("/", data=self.dados_validos())
                pagina_sucesso = self.client.get(resposta.url)

        self.assertEqual(Pedido.objects.count(), 1)
        self.assertFalse(pagina_sucesso.context["email_enviado"])
        self.assertContains(
            pagina_sucesso,
            "notificação(ões) por e-mail não puderam ser enviadas",
        )

    def test_rejeita_cadastro_sem_dimensao(self):
        dados = self.dados_validos()
        dados.update({"dimensao_x": "", "dimensao_y": "", "dimensao_z": ""})

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Informe pelo menos uma dimensão da peça.")
        self.assertEqual(len(resposta.context["form"].non_field_errors()), 1)
        self.assertNotContains(resposta, "pedido_ao_menos_uma_dimensao")
        self.assertFalse(Pedido.objects.exists())

    def test_rejeita_cadastro_sem_arquivo_stl_sem_excecao(self):
        dados = self.dados_validos()
        dados.pop("arquivo_stl")

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 200)
        self.assertIn("arquivo_stl", resposta.context["form"].errors)
        self.assertFalse(Pedido.objects.exists())

    def test_formulario_informa_dimensoes_em_milimetros_sem_unidade(self):
        resposta = self.client.get("/")

        self.assertContains(resposta, "Dimensão X (mm)")
        self.assertContains(resposta, "Dimensão Y (mm)")
        self.assertContains(resposta, "Dimensão Z (mm)")
        self.assertNotContains(resposta, "Unidade de medida")

    def test_pagina_principal_oferece_consulta_de_status(self):
        resposta = self.client.get("/")

        self.assertContains(resposta, "Verificar status do pedido")
        self.assertContains(
            resposta,
            reverse("pedidos:verificar_status"),
        )

    def test_rejeita_arquivo_com_extensao_stl_e_conteudo_invalido(self):
        dados = self.dados_validos()
        dados["arquivo_stl"] = SimpleUploadedFile(
            "peca.stl", b"x" * 100, content_type="application/octet-stream"
        )

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "O conteúdo do arquivo não é um STL válido.")
        self.assertFalse(Pedido.objects.exists())

    def test_salva_fotos_de_referencia(self):
        dados = self.dados_validos()
        dados["fotos"] = [
            SimpleUploadedFile("referencia-1.png", PNG_VALIDO, content_type="image/png"),
            SimpleUploadedFile("referencia-2.png", PNG_VALIDO, content_type="image/png"),
        ]

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(PedidoAnexo.objects.count(), 2)
        for anexo in PedidoAnexo.objects.all():
            self.assertEqual(Path(anexo.arquivo.path).read_bytes(), PNG_VALIDO)
            self.assertTrue(anexo.arquivo.url.startswith("/media/"))

    def test_rejeita_foto_com_conteudo_invalido(self):
        dados = self.dados_validos()
        dados["fotos"] = [
            SimpleUploadedFile("referencia.png", b"texto invalido", content_type="image/png")
        ]

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "O conteúdo da foto não corresponde ao formato informado.")
        self.assertFalse(Pedido.objects.exists())

    def test_rejeita_envio_quando_nao_ha_espaco_sem_apagar_pedidos_ativos(self):
        with patch("pedidos.storage.tamanho_projeto", return_value=500 * MIB):
            resposta = self.client.post("/", data=self.dados_validos())

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Entre em contato com a sala de impressão 3D")
        self.assertFalse(Pedido.objects.exists())

    def test_rejeita_mais_de_duas_fotos(self):
        dados = self.dados_validos()
        dados["fotos"] = [
            SimpleUploadedFile(
                f"referencia-{indice}.png",
                PNG_VALIDO,
                content_type="image/png",
            )
            for indice in range(3)
        ]

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "É possível enviar no máximo 2 fotos.")
        self.assertFalse(Pedido.objects.exists())


class EdicaoSolicitacaoTests(TestCase):
    def setUp(self):
        self.diretorio_media = tempfile.TemporaryDirectory()
        self.addCleanup(self.diretorio_media.cleanup)
        configuracoes = self.settings(
            BASE_DIR=self.diretorio_media.name,
            MEDIA_ROOT=self.diretorio_media.name,
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            ADMIN_NOTIFICATION_EMAIL="admin@example.edu",
        )
        configuracoes.enable()
        self.addCleanup(configuracoes.disable)
        cache.clear()
        self.codigo = "token-secreto"
        self.pedido = Pedido.objects.create(
            matricula="20261234",
            email="aluno@example.edu",
            telefone="",
            arquivo_stl="",
            nome_arquivo_original="modelo.stl",
            quantidade=2,
            dimensao_x="12.50",
            disciplina="Prototipagem",
            descricao="Peça para atividade da disciplina.",
            cor_preferida="",
            link_video="",
            status=Pedido.Status.AGUARDANDO,
            codigo_autorizacao_hash=make_password(self.codigo),
            codigo_autorizacao_indice=indice_codigo_autorizacao(self.codigo),
        )
        self.pedido.arquivo_stl.save("modelo.stl", ContentFile(STL_VALIDO))

    def autorizar_edicao(self, codigo=None):
        return self.client.post(
            reverse("pedidos:autorizar_edicao"),
            {"codigo_autorizacao": codigo or self.codigo},
        )

    def test_formulario_de_edicao_solicita_apenas_o_codigo(self):
        resposta = self.client.get(reverse("pedidos:autorizar_edicao"))

        self.assertContains(resposta, 'name="codigo_autorizacao"')
        self.assertNotContains(resposta, "Protocolo")

    def test_consulta_status_com_codigo_valido(self):
        self.pedido.status = Pedido.Status.EM_EXECUCAO
        self.pedido.save(update_fields=["status"])

        resposta = self.client.post(
            reverse("pedidos:verificar_status"),
            {"codigo_autorizacao": self.codigo},
        )

        self.assertContains(resposta, "Em execução")
        self.assertNotContains(resposta, str(self.pedido.protocolo))

    def test_consulta_status_rejeita_codigo_invalido(self):
        resposta = self.client.post(
            reverse("pedidos:verificar_status"),
            {"codigo_autorizacao": "incorreto"},
        )

        self.assertContains(
            resposta,
            "Não foi possível localizar um pedido com esse código.",
        )
        self.assertNotContains(resposta, "Estado atual do pedido")

    def test_consulta_status_respeita_limite_de_tentativas(self):
        url = reverse("pedidos:verificar_status")
        for _ in range(10):
            self.client.post(url, {"codigo_autorizacao": "incorreto"})

        resposta = self.client.post(
            url,
            {"codigo_autorizacao": self.codigo},
        )

        self.assertContains(
            resposta,
            "Limite de tentativas atingido. Tente novamente em 15 minutos.",
        )
        self.assertNotContains(resposta, "Estado atual do pedido")

    def dados_edicao(self):
        return {
            "quantidade": "3",
            "matricula": self.pedido.matricula,
            "email": self.pedido.email,
            "telefone": "",
            "dimensao_x": "12.5",
            "dimensao_y": "",
            "dimensao_z": "",
            "disciplina": self.pedido.disciplina,
            "descricao": "Descrição atualizada.",
            "cor_preferida": "",
            "link_video": "",
        }

    def test_codigo_invalido_nao_autoriza_edicao(self):
        resposta = self.autorizar_edicao("incorreto")

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(
            resposta,
            "Não foi possível validar o código informado.",
        )
        url_edicao = reverse(
            "pedidos:editar",
            kwargs={"protocolo": self.pedido.protocolo},
        )
        self.assertRedirects(self.client.get(url_edicao), reverse("pedidos:autorizar_edicao"))

    def test_codigo_valido_autoriza_e_salva_alteracoes(self):
        resposta = self.autorizar_edicao()
        self.assertRedirects(
            resposta,
            reverse("pedidos:editar", kwargs={"protocolo": self.pedido.protocolo}),
        )
        formulario_edicao = self.client.get(resposta.url)
        self.assertEqual(formulario_edicao.status_code, 200)
        self.assertContains(formulario_edicao, "Arquivo atual:")
        self.assertNotContains(formulario_edicao, 'name="arquivo_stl-clear"')

        resposta = self.client.post(
            resposta.url,
            data=self.dados_edicao(),
        )

        self.assertRedirects(resposta, reverse("pedidos:cadastro"))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.quantidade, 3)
        self.assertTrue(self.pedido.arquivo_stl)
        self.assertTrue(Path(self.pedido.arquivo_stl.path).exists())
        self.assertEqual(self.pedido.status, Pedido.Status.AGUARDANDO)
        self.assertRedirects(
            self.client.get(
                reverse("pedidos:editar", kwargs={"protocolo": self.pedido.protocolo})
            ),
            reverse("pedidos:autorizar_edicao"),
        )

    def test_editar_pedido_com_problema_retorna_para_aguardando_e_registra_historico(self):
        self.pedido.status = Pedido.Status.PROBLEMA
        self.pedido.save(update_fields=["status"])
        self.autorizar_edicao()

        resposta = self.client.post(
            reverse("pedidos:editar", kwargs={"protocolo": self.pedido.protocolo}),
            data=self.dados_edicao(),
        )

        self.assertRedirects(resposta, reverse("pedidos:cadastro"))
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.status, Pedido.Status.AGUARDANDO)
        evento = self.pedido.historico.get()
        self.assertEqual(evento.status_anterior, Pedido.Status.PROBLEMA)
        self.assertEqual(evento.novo_status, Pedido.Status.AGUARDANDO)

    def test_nao_permite_editar_pedido_concluido(self):
        self.pedido.status = Pedido.Status.CONCLUIDO
        self.pedido.save(update_fields=["status"])

        resposta = self.autorizar_edicao()

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Esta solicitação não está disponível para edição.")

    def test_limita_tentativas_de_validacao_do_codigo(self):
        for _ in range(10):
            self.autorizar_edicao("incorreto")

        resposta = self.autorizar_edicao("incorreto")

        self.assertContains(
            resposta,
            "Limite de tentativas atingido. Tente novamente em 15 minutos.",
        )


class LimpezaArmazenamentoTests(TestCase):
    def setUp(self):
        self.diretorio_projeto = tempfile.TemporaryDirectory()
        self.addCleanup(self.diretorio_projeto.cleanup)
        configuracoes = self.settings(
            BASE_DIR=self.diretorio_projeto.name,
            MEDIA_ROOT=self.diretorio_projeto.name,
        )
        configuracoes.enable()
        self.addCleanup(configuracoes.disable)

    def criar_pedido_concluido(self, matricula):
        pedido = Pedido.objects.create(
            matricula=matricula,
            email=f"{matricula}@example.edu",
            arquivo_stl="",
            nome_arquivo_original="modelo.stl",
            quantidade=1,
            dimensao_x="12.50",
            disciplina="Prototipagem",
            descricao="Peça concluída.",
            status=Pedido.Status.CONCLUIDO,
            codigo_autorizacao_hash=make_password("codigo"),
        )
        pedido.arquivo_stl.save("modelo.stl", ContentFile(STL_VALIDO))
        HistoricoPedido.objects.create(
            pedido=pedido,
            status_anterior=Pedido.Status.EM_EXECUCAO,
            novo_status=Pedido.Status.CONCLUIDO,
        )
        return pedido

    def momento(self, ano, mes, dia, hora=12):
        return timezone.make_aware(
            datetime(ano, mes, dia, hora),
            timezone.get_current_timezone(),
        )

    def test_libera_arquivos_de_concluido_e_preserva_pedido_e_historico(self):
        pedido = self.criar_pedido_concluido("20260001")
        caminho_stl = pedido.arquivo_stl.path
        arquivo_novo = SimpleUploadedFile("novo.stl", STL_VALIDO)

        with patch(
            "pedidos.storage.tamanho_projeto",
            side_effect=[501 * MIB, 470 * MIB, 470 * MIB],
        ):
            with reservar_espaco_para_upload([arquivo_novo]):
                pass

        pedido.refresh_from_db()
        self.assertFalse(pedido.arquivo_stl)
        self.assertIsNotNone(pedido.arquivos_removidos_em)
        self.assertFalse(Path(caminho_stl).exists())
        self.assertTrue(Pedido.objects.filter(pk=pedido.pk).exists())
        self.assertEqual(pedido.historico.count(), 1)

    def test_limpeza_mensal_preserva_registro_e_remove_arquivo_com_mais_de_seis_meses(self):
        pedido = self.criar_pedido_concluido("20260002")
        caminho_stl = pedido.arquivo_stl.path
        Pedido.objects.filter(pk=pedido.pk).update(
            enviado_em=self.momento(2026, 2, 27)
        )
        estado = EstadoLimpezaArmazenamento.objects.create(pk=1)
        agora = self.momento(2026, 8, 30, 2)

        with (
            patch("pedidos.storage.timezone.now", return_value=agora),
            patch("pedidos.storage.tamanho_projeto", return_value=100 * MIB),
        ):
            verificar_limpeza_armazenamento()

        pedido.refresh_from_db()
        estado.refresh_from_db()
        self.assertFalse(pedido.arquivo_stl)
        self.assertFalse(Path(caminho_stl).exists())
        self.assertTrue(Pedido.objects.filter(pk=pedido.pk).exists())
        self.assertIsNotNone(pedido.arquivos_removidos_em)
        self.assertEqual(estado.ultima_limpeza_mensal, datetime(2026, 8, 1).date())

    def test_agenda_limpeza_na_proxima_meia_noite_ao_passar_de_480_mib(self):
        EstadoLimpezaArmazenamento.objects.create(
            pk=1,
            ultima_limpeza_mensal=datetime(2026, 9, 1).date(),
        )
        agora = self.momento(2026, 9, 10, 10)

        with (
            patch("pedidos.storage.timezone.now", return_value=agora),
            patch("pedidos.storage.tamanho_projeto", return_value=481 * MIB),
        ):
            verificar_limpeza_armazenamento()

        estado = EstadoLimpezaArmazenamento.objects.get(pk=1)
        limpeza_local = timezone.localtime(estado.limpeza_agendada_em)
        self.assertEqual(limpeza_local, self.momento(2026, 9, 11, 0))
