from datetime import datetime, timedelta
import tempfile

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pedidos.models import HistoricoPedido, Pedido, PedidoAnexo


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


class ListagemPedidosTests(TestCase):
    def setUp(self):
        self.diretorio_projeto = tempfile.TemporaryDirectory()
        self.addCleanup(self.diretorio_projeto.cleanup)
        configuracoes = self.settings(
            BASE_DIR=self.diretorio_projeto.name,
            MEDIA_ROOT=self.diretorio_projeto.name,
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            ADMIN_NOTIFICATION_EMAIL="equipe@example.edu",
        )
        configuracoes.enable()
        self.addCleanup(configuracoes.disable)
        mail.outbox = []

        self.usuario = get_user_model().objects.create_user(
            username="equipe",
            email="equipe@example.edu",
            password="senha-segura",
            is_staff=True,
        )
        self.client.force_login(self.usuario)

    def criar_pedido(self, status, matricula):
        return Pedido.objects.create(
            matricula=matricula,
            email=f"{matricula}@example.edu",
            arquivo_stl="pedidos/modelo.stl",
            nome_arquivo_original="modelo.stl",
            quantidade=1,
            dimensao_x="12.50",
            disciplina="Prototipagem",
            descricao="Peça de teste.",
            status=status,
            codigo_autorizacao_hash="hash",
        )

    def registrar_transicao(self, pedido, status_anterior, novo_status, momento):
        historico = HistoricoPedido.objects.create(
            pedido=pedido,
            status_anterior=status_anterior,
            novo_status=novo_status,
        )
        HistoricoPedido.objects.filter(pk=historico.pk).update(alterado_em=momento)
        Pedido.objects.filter(pk=pedido.pk).update(status=novo_status)
        pedido.status = novo_status

    def momento(self, ano, mes, dia):
        return timezone.make_aware(
            datetime(ano, mes, dia, 12, 0),
            timezone.get_current_timezone(),
        )

    def test_usuario_sem_permissao_de_equipe_nao_acessa_listagem(self):
        self.client.logout()

        resposta = self.client.get(reverse("gestao:listagem"))

        self.assertEqual(resposta.status_code, 302)
        self.assertIn("/admin/login/", resposta.url)

    def test_lista_solicitacoes_com_estado_identificado(self):
        self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        self.criar_pedido(Pedido.Status.CONCLUIDO, "20260002")

        resposta = self.client.get(reverse("gestao:listagem"))

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Aguardando")
        self.assertContains(resposta, "Concluído")
        self.assertContains(resposta, "Dimensões (mm)")
        self.assertEqual(resposta.context["total_pedidos"], 2)
        self.assertContains(resposta, "Estatísticas")

    def test_estatisticas_contam_estado_atual_por_mes_de_envio(self):
        hoje = timezone.localdate()
        if hoje.month == 1:
            ano_anterior, mes_anterior = hoje.year - 1, 12
        else:
            ano_anterior, mes_anterior = hoje.year, hoje.month - 1

        pedido_concluido = self.criar_pedido(
            Pedido.Status.AGUARDANDO,
            "20260001",
        )
        pedido_sem_conclusao = self.criar_pedido(
            Pedido.Status.AGUARDANDO,
            "20260002",
        )
        pedido_mes_anterior = self.criar_pedido(
            Pedido.Status.CONCLUIDO,
            "20260003",
        )
        pedido_com_problema = self.criar_pedido(
            Pedido.Status.PROBLEMA,
            "20260004",
        )
        Pedido.objects.filter(pk=pedido_concluido.pk).update(
            enviado_em=self.momento(hoje.year, hoje.month, 1)
        )
        Pedido.objects.filter(pk=pedido_sem_conclusao.pk).update(
            enviado_em=self.momento(hoje.year, hoje.month, 2)
        )
        Pedido.objects.filter(pk=pedido_mes_anterior.pk).update(
            enviado_em=self.momento(ano_anterior, mes_anterior, 1)
        )
        Pedido.objects.filter(pk=pedido_com_problema.pk).update(
            enviado_em=self.momento(hoje.year, hoje.month, 10)
        )

        self.registrar_transicao(
            pedido_concluido,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.CONCLUIDO,
            self.momento(hoje.year, hoje.month, 3),
        )
        self.registrar_transicao(
            pedido_concluido,
            Pedido.Status.CONCLUIDO,
            Pedido.Status.PROBLEMA,
            self.momento(hoje.year, hoje.month, 4),
        )
        self.registrar_transicao(
            pedido_concluido,
            Pedido.Status.PROBLEMA,
            Pedido.Status.AGUARDANDO,
            self.momento(hoje.year, hoje.month, 5),
        )
        self.registrar_transicao(
            pedido_concluido,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.PROBLEMA,
            self.momento(hoje.year, hoje.month, 6),
        )
        self.registrar_transicao(
            pedido_concluido,
            Pedido.Status.PROBLEMA,
            Pedido.Status.AGUARDANDO,
            self.momento(hoje.year, hoje.month, 7),
        )
        self.registrar_transicao(
            pedido_concluido,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.CONCLUIDO,
            self.momento(hoje.year, hoje.month, 8),
        )
        self.registrar_transicao(
            pedido_mes_anterior,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.CONCLUIDO,
            self.momento(hoje.year, hoje.month, 9),
        )

        resposta = self.client.get(reverse("gestao:estatisticas"))

        self.assertEqual(resposta.status_code, 200)
        estatistica = next(
            item
            for item in resposta.context["estatisticas"]
            if item["mes"].year == hoje.year and item["mes"].month == hoje.month
        )
        self.assertEqual(estatistica["pedidos"], 3)
        self.assertEqual(estatistica["concluidos"], 1)
        self.assertEqual(estatistica["problemas"], 1)
        self.assertEqual(estatistica["taxa_sucesso"], round(1 / 3 * 100, 1))
        self.assertContains(resposta, "Potência média aproximada: 175 W")
        self.assertContains(resposta, "Consumo estimado:")
        self.assertContains(resposta, 'style="height: 100.0%;"')

        estatistica_mes_anterior = next(
            item
            for item in resposta.context["estatisticas"]
            if (item["mes"].year, item["mes"].month)
            == (ano_anterior, mes_anterior)
        )
        self.assertEqual(estatistica_mes_anterior["pedidos"], 1)
        self.assertEqual(estatistica_mes_anterior["concluidos"], 1)

    def test_estatisticas_estimam_energia_pelo_tempo_em_execucao(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260005")
        agora = timezone.now()
        historico_inicial = HistoricoPedido.objects.create(
            pedido=pedido,
            status_anterior="",
            novo_status=Pedido.Status.AGUARDANDO,
        )
        HistoricoPedido.objects.filter(pk=historico_inicial.pk).update(
            alterado_em=agora - timedelta(hours=5)
        )
        self.registrar_transicao(
            pedido,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.EM_EXECUCAO,
            agora - timedelta(hours=4),
        )
        self.registrar_transicao(
            pedido,
            Pedido.Status.EM_EXECUCAO,
            Pedido.Status.AGUARDANDO,
            agora - timedelta(hours=2),
        )
        self.registrar_transicao(
            pedido,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.EM_EXECUCAO,
            agora - timedelta(hours=1),
        )

        resposta = self.client.get(reverse("gestao:estatisticas"))
        estatistica = next(
            item
            for item in resposta.context["estatisticas"]
            if item["mes"].year == timezone.localdate().year
            and item["mes"].month == timezone.localdate().month
        )

        self.assertAlmostEqual(estatistica["horas_execucao"], 3.0, places=1)
        self.assertAlmostEqual(estatistica["energia_minima_kwh"], 0.3, places=1)
        self.assertAlmostEqual(estatistica["energia_aproximada_kwh"], 0.53, places=1)
        self.assertAlmostEqual(estatistica["energia_maxima_kwh"], 0.75, places=1)

    def test_estatisticas_dividem_tempo_de_execucao_entre_meses(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260006")
        agora_local = timezone.localtime()
        inicio_mes = timezone.make_aware(
            datetime(agora_local.year, agora_local.month, 1),
            timezone.get_current_timezone(),
        )
        inicio_execucao = inicio_mes - timedelta(hours=1)
        fim_execucao = inicio_mes + timedelta(hours=1)
        historico_inicial = HistoricoPedido.objects.create(
            pedido=pedido,
            status_anterior="",
            novo_status=Pedido.Status.AGUARDANDO,
        )
        HistoricoPedido.objects.filter(pk=historico_inicial.pk).update(
            alterado_em=inicio_execucao - timedelta(hours=1)
        )
        self.registrar_transicao(
            pedido,
            Pedido.Status.AGUARDANDO,
            Pedido.Status.EM_EXECUCAO,
            inicio_execucao,
        )
        self.registrar_transicao(
            pedido,
            Pedido.Status.EM_EXECUCAO,
            Pedido.Status.AGUARDANDO,
            fim_execucao,
        )

        resposta = self.client.get(reverse("gestao:estatisticas"))
        mes_anterior = (inicio_mes - timedelta(days=1))
        estatisticas_por_mes = {
            (item["mes"].year, item["mes"].month): item
            for item in resposta.context["estatisticas"]
        }

        anterior = estatisticas_por_mes[(mes_anterior.year, mes_anterior.month)]
        atual = estatisticas_por_mes[(inicio_mes.year, inicio_mes.month)]
        self.assertEqual(anterior["horas_execucao"], 1.0)
        self.assertEqual(atual["horas_execucao"], 1.0)

    def test_estatisticas_exigem_permissao_de_equipe(self):
        estudante = get_user_model().objects.create_user(
            username="estudante-estatisticas",
            password="senha-segura",
        )
        self.client.force_login(estudante)

        resposta = self.client.get(reverse("gestao:estatisticas"))

        self.assertEqual(resposta.status_code, 302)
        self.assertIn("/admin/login/", resposta.url)

    def test_filtra_solicitacoes_por_estado(self):
        self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        self.criar_pedido(Pedido.Status.CONCLUIDO, "20260002")

        resposta = self.client.get(
            reverse("gestao:listagem"),
            {"status": Pedido.Status.CONCLUIDO},
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.context["pagina"].paginator.count, 1)
        self.assertContains(resposta, "20260002")
        self.assertNotContains(resposta, "20260001")

    def test_abas_e_paginacao_respondem_com_fragmento_ajax(self):
        for indice in range(26):
            self.criar_pedido(
                Pedido.Status.AGUARDANDO,
                f"2026{indice:04d}",
            )

        resposta = self.client.get(
            reverse("gestao:listagem"),
            {"status": Pedido.Status.AGUARDANDO, "page": 2},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertTemplateUsed(resposta, "gestao/_conteudo_listagem.html")
        self.assertEqual(resposta.context["pagina"].number, 2)
        self.assertEqual(resposta.context["pagina"].paginator.count, 26)
        self.assertContains(resposta, "aria-current=\"page\"")
        self.assertContains(resposta, "status=aguardando&amp;page=1")

    def test_detalhes_e_atualizacao_de_estado_registram_historico(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:detalhe", kwargs={"protocolo": pedido.protocolo})

        resposta = self.client.get(url)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Dados da solicitação")
        self.assertContains(resposta, "Atualizar estado")

        mail.outbox = []
        with self.settings(
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
            ADMIN_NOTIFICATION_EMAIL="",
        ):
            resposta = self.client.post(
                url,
                {
                    "status": Pedido.Status.EM_EXECUCAO,
                    "observacao": "Impressão iniciada.",
                },
            )

        self.assertRedirects(resposta, url)
        pedido.refresh_from_db()
        evento = pedido.historico.get()
        self.assertEqual(pedido.status, Pedido.Status.EM_EXECUCAO)
        self.assertEqual(evento.status_anterior, Pedido.Status.AGUARDANDO)
        self.assertEqual(evento.novo_status, Pedido.Status.EM_EXECUCAO)
        self.assertEqual(evento.observacao, "Impressão iniciada.")
        self.assertEqual(evento.administrador, self.usuario)
        self.assertEqual(len(mail.outbox), 2)
        email_solicitante = next(
            email for email in mail.outbox if pedido.email in email.to
        )
        email_equipe = next(
            email for email in mail.outbox if self.usuario.email in email.to
        )
        self.assertIn("Em execução", email_solicitante.body)
        self.assertIn("Impressão iniciada.", email_solicitante.body)
        self.assertIn("atualizado", email_equipe.body)

    def test_nao_registra_estado_igual_sem_observacao(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:detalhe", kwargs={"protocolo": pedido.protocolo})

        resposta = self.client.post(
            url,
            {"status": Pedido.Status.AGUARDANDO, "observacao": ""},
        )

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Escolha outro estado ou informe uma observação")
        self.assertFalse(pedido.historico.exists())

    def test_observacao_sem_mudar_estado_entra_no_historico(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:detalhe", kwargs={"protocolo": pedido.protocolo})

        resposta = self.client.post(
            url,
            {
                "status": Pedido.Status.AGUARDANDO,
                "observacao": "Aguardando confirmação do solicitante.",
            },
        )

        self.assertRedirects(resposta, url)
        evento = pedido.historico.get()
        self.assertEqual(evento.status_anterior, Pedido.Status.AGUARDANDO)
        self.assertEqual(evento.novo_status, Pedido.Status.AGUARDANDO)
        self.assertEqual(evento.observacao, "Aguardando confirmação do solicitante.")

    def test_usuario_sem_permissao_nao_acessa_detalhes(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        usuario = get_user_model().objects.create_user(
            username="estudante", password="senha-segura"
        )
        self.client.force_login(usuario)

        resposta = self.client.get(
            reverse("gestao:detalhe", kwargs={"protocolo": pedido.protocolo})
        )

        self.assertEqual(resposta.status_code, 302)
        self.assertIn("/admin/login/", resposta.url)

    def test_download_do_modelo_requer_acesso_da_equipe(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        usuario = get_user_model().objects.create_user(
            username="visitante", password="senha-segura"
        )
        conteudo = b"modelo STL de teste"
        url = reverse(
            "gestao:baixar_modelo",
            kwargs={"protocolo": pedido.protocolo},
        )

        with tempfile.TemporaryDirectory() as diretorio:
            with override_settings(MEDIA_ROOT=diretorio):
                pedido.arquivo_stl.save("modelo.stl", ContentFile(conteudo))
                resposta = self.client.get(url)

                self.assertEqual(resposta.status_code, 200)
                self.assertIn("attachment", resposta["Content-Disposition"])
                self.assertEqual(b"".join(resposta.streaming_content), conteudo)

                self.client.force_login(usuario)
                resposta = self.client.get(url)
                self.assertEqual(resposta.status_code, 302)
                self.assertIn("/admin/login/", resposta.url)

    def test_edicao_altera_dados_sem_mudar_estado(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:editar", kwargs={"protocolo": pedido.protocolo})
        dados = {
            "quantidade": "3",
            "matricula": "20269999",
            "email": "novo@example.edu",
            "telefone": "11999999999",
            "dimensao_x": "25",
            "dimensao_y": "",
            "dimensao_z": "",
            "disciplina": "Prototipagem avançada",
            "descricao": "Descrição atualizada.",
            "cor_preferida": "Azul",
            "link_video": "",
        }

        with tempfile.TemporaryDirectory() as diretorio:
            with override_settings(MEDIA_ROOT=diretorio):
                pedido.arquivo_stl.save("modelo.stl", ContentFile(STL_VALIDO))
                resposta = self.client.post(url, data=dados)

                self.assertRedirects(
                    resposta,
                    reverse("gestao:detalhe", kwargs={"protocolo": pedido.protocolo}),
                )
        pedido.refresh_from_db()
        self.assertEqual(pedido.matricula, "20269999")
        self.assertEqual(pedido.quantidade, 3)
        self.assertEqual(pedido.status, Pedido.Status.AGUARDANDO)

    def test_edicao_notifica_equipe(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:editar", kwargs={"protocolo": pedido.protocolo})
        dados = {
            "quantidade": "2",
            "matricula": "20260002",
            "email": pedido.email,
            "telefone": "",
            "dimensao_x": "12.5",
            "dimensao_y": "",
            "dimensao_z": "",
            "disciplina": pedido.disciplina,
            "descricao": pedido.descricao,
            "cor_preferida": "",
            "link_video": "",
        }
        mail.outbox = []

        with tempfile.TemporaryDirectory() as diretorio:
            with override_settings(MEDIA_ROOT=diretorio):
                pedido.arquivo_stl.save("modelo.stl", ContentFile(STL_VALIDO))
                with self.settings(
                    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                    ADMIN_NOTIFICATION_EMAIL="",
                ):
                    resposta = self.client.post(url, data=dados)

        self.assertEqual(resposta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.usuario.email, mail.outbox[0].to)
        self.assertIn(str(pedido.protocolo), mail.outbox[0].body)

    def test_edicao_de_stl_remove_arquivo_anterior(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:editar", kwargs={"protocolo": pedido.protocolo})
        dados = {
            "arquivo_stl": SimpleUploadedFile(
                "novo-modelo.stl",
                STL_VALIDO,
                content_type="application/octet-stream",
            ),
            "quantidade": "1",
            "matricula": pedido.matricula,
            "email": pedido.email,
            "telefone": "",
            "dimensao_x": "12.5",
            "dimensao_y": "",
            "dimensao_z": "",
            "disciplina": pedido.disciplina,
            "descricao": pedido.descricao,
            "cor_preferida": "",
            "link_video": "",
        }

        with tempfile.TemporaryDirectory() as diretorio:
            with override_settings(MEDIA_ROOT=diretorio):
                pedido.arquivo_stl.save("modelo-antigo.stl", ContentFile(b"antigo"))
                nome_antigo = pedido.arquivo_stl.name

                resposta = self.client.post(url, data=dados)

                self.assertRedirects(
                    resposta,
                    reverse("gestao:detalhe", kwargs={"protocolo": pedido.protocolo}),
                )
                pedido.refresh_from_db()
                self.assertEqual(pedido.nome_arquivo_original, "novo-modelo.stl")
                self.assertNotEqual(pedido.arquivo_stl.name, nome_antigo)
                self.assertFalse(pedido.arquivo_stl.storage.exists(nome_antigo))
                self.assertTrue(pedido.arquivo_stl.storage.exists(pedido.arquivo_stl.name))

    def test_exclusao_exige_confirmacao_e_remove_arquivos_e_historico(self):
        pedido = self.criar_pedido(Pedido.Status.AGUARDANDO, "20260001")
        url = reverse("gestao:excluir", kwargs={"protocolo": pedido.protocolo})

        with tempfile.TemporaryDirectory() as diretorio:
            with override_settings(MEDIA_ROOT=diretorio):
                pedido.arquivo_stl.save("modelo.stl", ContentFile(b"modelo"))
                anexo = PedidoAnexo.objects.create(
                    pedido=pedido,
                    arquivo=ContentFile(b"foto", name="referencia.png"),
                )
                HistoricoPedido.objects.create(
                    pedido=pedido,
                    status_anterior="",
                    novo_status=Pedido.Status.AGUARDANDO,
                    observacao="Solicitação cadastrada.",
                )
                nomes_arquivos = [pedido.arquivo_stl.name, anexo.arquivo.name]
                armazenamento = pedido.arquivo_stl.storage

                resposta = self.client.get(url)
                self.assertEqual(resposta.status_code, 200)
                self.assertTrue(Pedido.objects.filter(pk=pedido.pk).exists())
                self.assertContains(resposta, "Não será possível desfazê-la")

                mail.outbox = []
                with self.settings(
                    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                    ADMIN_NOTIFICATION_EMAIL="",
                ):
                    resposta = self.client.post(url)

                self.assertRedirects(resposta, reverse("gestao:listagem"))
                self.assertFalse(Pedido.objects.filter(pk=pedido.pk).exists())
                self.assertFalse(HistoricoPedido.objects.filter(pedido=pedido).exists())
                self.assertFalse(PedidoAnexo.objects.filter(pedido=pedido).exists())
                self.assertFalse(any(armazenamento.exists(nome) for nome in nomes_arquivos))
                self.assertEqual(len(mail.outbox), 1)
                self.assertIn(self.usuario.email, mail.outbox[0].to)
                self.assertIn("excluída", mail.outbox[0].body)
