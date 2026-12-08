from django import forms
from django.forms import inlineformset_factory

from core.forms import StyledModelForm
from inventory.models import InventoryItem
from organization.models import Employee, Supplier
from supportdesk.models import ServiceOrder, ServiceOrderItemUsage


class ServiceOrderForm(StyledModelForm):
    """Formulário principal para registro e atualização de Ordens de Serviço de TI."""
    class Meta:
        model = ServiceOrder
        fields = [
            "service_type",
            "title",
            "short_description",
            "equipment",
            "supplier",
            "service_value",
            "has_warranty",
            "attended_user",
            "department",
            "branch",
            "technician",
            "service_datetime",
            "status",
            "solution_description",
        ]
        labels = {
            "service_type": "Tipo de Serviço",
            "equipment": "Equipamento",
            "supplier": "Terceiro / Fornecedor",
            "service_value": "Valor do Serviço (R$)",
            "has_warranty": "Teve Garantia?",
            "attended_user": "Usuário Atendido (interno)",
            "technician": "Técnico Responsável (interno)",
            "service_datetime": "Data/Hora do Serviço",
            "solution_description": "Serviço Efetuado / Solução Aplicada",
        }
        help_texts = {
            "service_type": "Interno usa usuário/técnico; terceirizado usa equipamento/fornecedor.",
        }
        widgets = {
            "solution_description": forms.Textarea(attrs={"rows": 4}),
            "service_datetime": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M",
                attrs={"type": "datetime-local"},
            ),
            "attended_user": forms.Select(attrs={"class": "searchable-select"}),
            "technician": forms.Select(attrs={"class": "searchable-select"}),
            "equipment": forms.Select(attrs={"class": "searchable-select"}),
            "supplier": forms.Select(attrs={"class": "searchable-select"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["equipment"].queryset = InventoryItem.objects.select_related(
            "branch", "assigned_employee__department"
        ).order_by("name", "brand", "model")
        self.fields["supplier"].queryset = Supplier.objects.order_by("legal_name")
        employees = Employee.objects.order_by("full_name")
        self.fields["attended_user"].queryset = employees
        self.fields["technician"].queryset = employees


class ServiceOrderItemUsageForm(StyledModelForm):
    """Formulário individual para cada linha de item/peça utilizada no atendimento."""
    class Meta:
        model = ServiceOrderItemUsage
        fields = ["item", "usage_type", "quantity"]
        widgets = {
            "item": forms.Select(attrs={"class": "searchable-select"}),
        }


# Formset dinâmico que permite associar múltiplos itens/peças a uma única Ordem de Serviço
ServiceOrderItemUsageFormSet = inlineformset_factory(
    ServiceOrder,
    ServiceOrderItemUsage,
    form=ServiceOrderItemUsageForm,
    extra=1,
    can_delete=True,
)

