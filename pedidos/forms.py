from django import forms
from django.core.exceptions import ValidationError

from .models import Pedido, validar_foto


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        arquivos = data if isinstance(data, (list, tuple)) else [data]
        if len(arquivos) > 5:
            raise ValidationError("É possível enviar no máximo 5 fotos.")
        return [super().clean(arquivo, initial) for arquivo in arquivos]


class PedidoForm(forms.ModelForm):
    fotos = MultipleFileField(
        required=False,
        label="Fotos de referência (opcional, até 5)",
        help_text="JPG, PNG ou WEBP, até 5 MB por foto.",
    )

    class Meta:
        model = Pedido
        fields = [
            "arquivo_stl",
            "quantidade",
            "matricula",
            "email",
            "telefone",
            "dimensao_x",
            "dimensao_y",
            "dimensao_z",
            "unidade",
            "disciplina",
            "descricao",
            "cor_preferida",
            "link_video",
        ]
        labels = {
            "arquivo_stl": "Arquivo STL",
            "quantidade": "Quantidade de peças",
            "matricula": "Matrícula do estudante",
            "email": "E-mail para contato",
            "telefone": "Telefone para contato (opcional)",
            "dimensao_x": "Dimensão X",
            "dimensao_y": "Dimensão Y",
            "dimensao_z": "Dimensão Z",
            "unidade": "Unidade de medida",
            "disciplina": "Disciplina relacionada",
            "descricao": "Descrição da peça",
            "cor_preferida": "Preferência de cor (opcional)",
            "link_video": "Link de vídeo demonstrativo (opcional)",
        }
        help_texts = {
            "arquivo_stl": "Arquivo .stl de até 25 MB.",
            "descricao": (
                "Descrições mais detalhadas aumentam as chances de uma "
                "impressão bem-sucedida."
            ),
        }
        widgets = {
            "dimensao_x": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "dimensao_y": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "dimensao_z": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "descricao": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        dados = super().clean()
        dimensoes = ("dimensao_x", "dimensao_y", "dimensao_z")
        if not any(dados.get(campo) is not None for campo in dimensoes):
            self.add_error(None, "Informe pelo menos uma dimensão da peça.")
        return dados

    def clean_fotos(self):
        fotos = self.cleaned_data["fotos"]
        for foto in fotos:
            validar_foto(foto)
        return fotos
