import base64
from pathlib import Path
import tempfile

from django.contrib.auth.hashers import check_password
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from .models import HistoricoPedido, Pedido, PedidoAnexo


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
        configuracoes = self.settings(MEDIA_ROOT=self.diretorio_media.name)
        configuracoes.enable()
        self.addCleanup(configuracoes.disable)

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
        self.assertNotIn(codigo, pedido.codigo_autorizacao_hash)

        segunda_confirmacao = self.client.get(resposta.url)
        self.assertEqual(segunda_confirmacao.status_code, 410)
        self.assertNotContains(segunda_confirmacao, codigo, status_code=410)

    def test_rejeita_cadastro_sem_dimensao(self):
        dados = self.dados_validos()
        dados.update({"dimensao_x": "", "dimensao_y": "", "dimensao_z": ""})

        resposta = self.client.post("/", data=dados)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Informe pelo menos uma dimensão da peça.")
        self.assertFalse(Pedido.objects.exists())

    def test_formulario_informa_dimensoes_em_milimetros_sem_unidade(self):
        resposta = self.client.get("/")

        self.assertContains(resposta, "Dimensão X (mm)")
        self.assertContains(resposta, "Dimensão Y (mm)")
        self.assertContains(resposta, "Dimensão Z (mm)")
        self.assertNotContains(resposta, "Unidade de medida")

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
