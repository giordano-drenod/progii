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
        if len(arquivos) > 2:
            raise ValidationError("É possível enviar no máximo 2 fotos.")
        return [super().clean(arquivo, initial) for arquivo in arquivos]


class PedidoForm(forms.ModelForm):
    fotos = MultipleFileField(
        required=False,
        label="Fotos de referência (opcional, até 2)",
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
            "dimensao_x": "Dimensão X (mm)",
            "dimensao_y": "Dimensão Y (mm)",
            "dimensao_z": "Dimensão Z (mm)",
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
            "arquivo_stl": forms.FileInput(),
            "dimensao_x": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "dimensao_y": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "dimensao_z": forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
            "descricao": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["arquivo_stl"].required = self.instance._state.adding
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "form-control")

    def clean_fotos(self):
        fotos = self.cleaned_data["fotos"]
        for foto in fotos:
            validar_foto(foto)
        return fotos


class CodigoPedidoForm(forms.Form):
    codigo_autorizacao = forms.CharField(
        label="Código do pedido",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off"},
            render_value=False,
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "form-control")
