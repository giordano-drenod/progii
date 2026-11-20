from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from pedidos.models import Pedido


class ListagemPedidosTests(TestCase):
    def setUp(self):
        usuario = get_user_model().objects.create_user(
            username="equipe", password="senha-segura", is_staff=True
        )
        self.client.force_login(usuario)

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
