from django import forms

from pedidos.models import Pedido


class StatusPedidoForm(forms.Form):
    status = forms.ChoiceField(
        choices=Pedido.Status.choices,
        label="Estado",
    )
    observacao = forms.CharField(
        label="Observação (opcional)",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, pedido, **kwargs):
        super().__init__(*args, **kwargs)
        self.status_atual = pedido.status
        self.fields["status"].initial = pedido.status
        for campo in self.fields.values():
            campo.widget.attrs.setdefault("class", "form-control")

    def clean(self):
        dados = super().clean()
        novo_status = dados.get("status")
        observacao = dados.get("observacao", "")

        if (
            novo_status
            and novo_status == self.status_atual
            and not observacao
        ):
            self.add_error(
                None,
                "Escolha outro estado ou informe uma observação para o histórico.",
            )
        return dados
