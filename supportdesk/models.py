from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from core.models import TimeStampedModel


class ServiceStatus(models.TextChoices):
    """
    Enumeração dos status de uma Ordem de Serviço / Atendimento Técnico:
    - OPEN: Aberto / Aguardando início do atendimento.
    - IN_PROGRESS: Em atendimento / análise pelo técnico de TI.
    - DONE: Concluído / Solução aplicada com sucesso.
    """
    OPEN = "open", "Aberto"
    IN_PROGRESS = "in_progress", "Em Atendimento"
    DONE = "done", "Concluido"


class ServiceItemUsageType(models.TextChoices):
    """
    Classificação do uso de itens em um atendimento:
    - EQUIPMENT: Equipamento que recebeu manutenção/suporte (não consome estoque).
    - PART: Peça, cabo ou insumo consumido/substituído (dá baixa no estoque).
    """
    EQUIPMENT = "equipment", "Equipamento Envolvido"
    PART = "part", "Peca/Item Consumido"


class ServiceType(models.TextChoices):
    """
    Classificação da origem do serviço:
    - INTERNAL: atendimento interno realizado por um técnico da equipe.
    - THIRD_PARTY: manutenção de equipamento executada por terceiro.
    """
    INTERNAL = "internal", "Interno"
    THIRD_PARTY = "third_party", "Terceirizado"


class ServiceOrder(TimeStampedModel):
    """
    Representa uma Ordem de Serviço / Atendimento de Suporte de TI.
    
    Registra data, horário, usuário solicitante/atendido, setor, filial,
    técnico executor, descrição do chamado, solução técnica aplicada e status.
    Também cobre manutenções terceirizadas, com equipamento, fornecedor,
    valor e informação de garantia.
    """

    service_type = models.CharField(
        "tipo de servico",
        max_length=20,
        choices=ServiceType.choices,
        default=ServiceType.INTERNAL,
    )
    title = models.CharField("titulo", max_length=160)
    short_description = models.CharField("descricao curta", max_length=255)
    solution_description = models.TextField("solucao aplicada")
    equipment = models.ForeignKey(
        "inventory.InventoryItem",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_orders",
        verbose_name="equipamento",
    )
    supplier = models.ForeignKey(
        "organization.Supplier",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="service_orders",
        verbose_name="terceiro / fornecedor",
    )
    service_value = models.DecimalField(
        "valor do servico (R$)",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    has_warranty = models.BooleanField("teve garantia", default=False)
    attended_user = models.ForeignKey(
        "organization.Employee",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="service_orders_as_customer",
        verbose_name="usuario atendido",
    )
    department = models.ForeignKey(
        "organization.Department",
        on_delete=models.PROTECT,
        related_name="service_orders",
        verbose_name="setor",
    )
    branch = models.ForeignKey(
        "organization.Branch",
        on_delete=models.PROTECT,
        related_name="service_orders",
        verbose_name="filial",
    )
    technician = models.ForeignKey(
        "organization.Employee",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="service_orders_as_technician",
        verbose_name="tecnico responsavel",
    )
    service_datetime = models.DateTimeField("data/hora do servico")
    status = models.CharField(
        "status",
        max_length=20,
        choices=ServiceStatus.choices,
        default=ServiceStatus.DONE,
    )

    class Meta:
        ordering = ("-service_datetime",)
        verbose_name = "ordem de servico"
        verbose_name_plural = "ordens de servico"

    def clean(self) -> None:
        """Valida as regras de serviços internos e de manutenções terceirizadas."""
        errors = {}

        persisted = None
        if self.pk and not self._state.adding:
            persisted = type(self).objects.filter(pk=self.pk).values(
                "service_type", "equipment_id", "supplier_id"
            ).first()

        if self.service_type == ServiceType.INTERNAL:
            if not self.attended_user_id:
                errors["attended_user"] = "Informe o usuario atendido para servicos internos."
            if not self.technician_id:
                errors["technician"] = "Informe o tecnico responsavel para servicos internos."
            if self.attended_user_id and self.department_id:
                if self.attended_user.department_id != self.department_id:
                    errors["department"] = "O setor deve corresponder ao usuario atendido."
            if self.attended_user_id and self.branch_id:
                if self.attended_user.branch_id != self.branch_id:
                    errors["branch"] = "A filial deve corresponder ao usuario atendido."
        elif self.service_type == ServiceType.THIRD_PARTY:
            allow_missing_equipment = bool(
                persisted
                and persisted["service_type"] == ServiceType.THIRD_PARTY
                and persisted["equipment_id"] is None
            )
            allow_missing_supplier = bool(
                persisted
                and persisted["service_type"] == ServiceType.THIRD_PARTY
                and persisted["supplier_id"] is None
            )
            if not self.equipment_id and not allow_missing_equipment:
                errors["equipment"] = "Informe o equipamento da manutencao."
            if not self.supplier_id and not allow_missing_supplier:
                errors["supplier"] = "Informe o terceiro/fornecedor responsavel."
            if self.service_value is None:
                errors["service_value"] = "Informe o valor do servico."
            if not self.department_id:
                errors["department"] = "Informe o setor do equipamento."
            if not self.branch_id:
                errors["branch"] = "Informe a filial do equipamento."

        if (
            self.department_id
            and self.branch_id
            and not self.department.branches.filter(pk=self.branch_id).exists()
        ):
            errors["branch"] = "A filial precisa estar habilitada para o setor informado."

        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        """Autopreenche setor e filial conforme o colaborador ou o equipamento."""
        if self.service_type == ServiceType.INTERNAL and self.attended_user_id:
            if not self.department_id:
                self.department = self.attended_user.department
            if not self.branch_id:
                self.branch = self.attended_user.branch
        if self.equipment_id:
            if not self.branch_id:
                self.branch = self.equipment.branch
            if not self.department_id and self.equipment.assigned_employee_id:
                self.department = self.equipment.assigned_employee.department
        self.full_clean()
        return super().save(*args, **kwargs)

    def __str__(self) -> str:
        return self.title


class ServiceOrderItemUsage(TimeStampedModel):
    """
    Itens e insumos associados à Ordem de Serviço.
    
    Se o tipo for 'PART', o serviço do sistema dará baixa automática nas unidades do estoque.
    """

    service_order = models.ForeignKey(
        ServiceOrder,
        on_delete=models.CASCADE,
        related_name="item_usages",
        verbose_name="ordem de servico",
    )
    item = models.ForeignKey(
        "inventory.InventoryItem",
        on_delete=models.PROTECT,
        related_name="service_usages",
        verbose_name="item",
    )
    usage_type = models.CharField(
        "tipo de uso",
        max_length=20,
        choices=ServiceItemUsageType.choices,
        default=ServiceItemUsageType.EQUIPMENT,
    )
    quantity = models.PositiveIntegerField("quantidade", default=1)
    stock_processed = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name = "item utilizado no servico"
        verbose_name_plural = "itens utilizados no servico"

    def clean(self) -> None:
        if self.quantity <= 0:
            raise ValidationError({"quantity": "A quantidade precisa ser maior que zero."})

    def __str__(self) -> str:
        return f"{self.service_order.title} - {self.item.name}"

