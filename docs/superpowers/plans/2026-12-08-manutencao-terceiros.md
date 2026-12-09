# Manutenção de terceiros e busca de pessoas — Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Registrar manutenções de equipamentos feitas por terceiros na área de Serviços existente e adicionar busca por nome nos selects de colaborador/técnico.

**Architecture:** Estender `supportdesk.ServiceOrder` com tipo de serviço, equipamento, fornecedor, valor e garantia, mantendo o fluxo interno atual. Os selects de pessoa passam a usar Tom Select via CDN, sem remover o `<select>` nativo do Django. Uma migração e testes cobrem as regras condicionais.

**Tech Stack:** Django 5.2/6.1, SQLite/PostgreSQL, templates server-side, Tailwind CDN, Tom Select 2.7.0.

**Spec:** `docs/superpowers/specs/2026-12-08-manutencao-terceiros-design.md`

## Global Constraints

- Não criar app/model separado: a manutenção terceirizada vive em `supportdesk.ServiceOrder`.
- `service_type` usa exatamente `internal` (padrão) e `third_party`.
- Interno exige `attended_user` e `technician`; terceirizado exige `equipment`, `supplier`, `service_value`, `department` e `branch`.
- `service_value=0.00` é válido; apenas `None` conta como ausente.
- Terceiro é sempre FK para `organization.Supplier`; não adicionar nome livre.
- Usar `TimeStampedModel`, `verbose_name` em pt-BR e `on_delete=SET_NULL` para equipamento/fornecedor.
- Tom Select 2.7.0 via jsDelivr; o `<select>` nativo deve continuar funcionando sem JavaScript.
- Rodar comandos com `.venv/bin/python manage.py ...`; a suíte atual tem 24 testes e deve continuar passando.
- Não alterar `README.md`; atualizar `AGENTS.md` no final.

## Review Focus

- Registros internos existentes após a migração: `service_type` deve assumir `internal` e continuar exigindo usuário/técnico.
- Terceirizado com equipamento sem colaborador vinculado: setor/filial escolhidos manualmente devem salvar; ausência deve gerar erro claro.
- Terceirizado com `service_value=0.00` e garantia: deve ser aceito, sem tratar zero como ausente.
- Equipamento excluído depois do registro: `SET_NULL` deve manter o serviço válido e as telas devem renderizar “—”.
- JavaScript/CDN indisponível: o formulário deve continuar enviando os valores pelos selects nativos; nenhum teste pode depender de Tom Select.

---

## Task 1: Modelo e migração do ServiceOrder

**Files:**
- Modify: `supportdesk/models.py:29-103`
- Create: `supportdesk/migrations/0003_serviceorder_equipment_serviceorder_has_warranty_and_more.py` (gerado)
- Test: `supportdesk/tests.py`

**Interfaces:**
- Consumes: `organization.Supplier`, `inventory.InventoryItem`, `TimeStampedModel`.
- Produces: `ServiceType.INTERNAL`, `ServiceType.THIRD_PARTY`; campos `service_type`, `equipment`, `supplier`, `service_value`, `has_warranty`; `attended_user`/`technician` anuláveis; `clean()`/`save()` condicionais.

- [ ] **Step 1: Escrever os testes de modelo que falham**

Criar `ThirdPartyServiceOrderModelTests` em `supportdesk/tests.py`, reutilizando o `setUp` de `ServiceOrderTests` e acrescentando `Supplier`, uma segunda `Branch` e um `InventoryItem` vinculado ao colaborador. Cobrir:

- `test_internal_service_defaults_to_internal`: OS sem `service_type` resulta em `ServiceType.INTERNAL`.
- `test_internal_service_requires_attended_user_and_technician`: `ValidationError.message_dict` contém `attended_user` e `technician`.
- `test_third_party_service_requires_equipment_supplier_and_value`: com os três vazios, as três chaves aparecem em `message_dict`.
- `test_third_party_service_accepts_zero_value_and_warranty`: `service_value=Decimal("0.00")`, `has_warranty=True`, `attended_user`/`technician` nulos; salva.
- `test_third_party_service_autofills_branch_and_department_from_equipment`: cria sem `department`/`branch`; espera os valores do equipamento/colaborador.
- `test_third_party_without_assigned_employee_uses_manual_department`: equipamento sem colaborador; setor/filial informados manualmente permanecem.
- `test_third_party_rejects_branch_not_enabled_for_department`: filial fora de `department.branches` gera erro em `branch`.
- `test_equipment_deletion_preserves_third_party_service`: após `equipment.delete()`, `service.equipment` é `None`.

Formato esperado das asserções:

```python
self.assertEqual(service.service_type, ServiceType.INTERNAL)
self.assertIn("attended_user", ctx.exception.message_dict)
self.assertIn("service_value", ctx.exception.message_dict)
self.assertEqual(service.service_value, Decimal("0.00"))
self.assertIsNone(service.attended_user)
self.assertEqual(service.branch, self.branch)
self.assertEqual(service.department, self.department)
```

- [ ] **Step 2: Rodar os testes para ver falhar**

Run: `.venv/bin/python manage.py test supportdesk.tests.ThirdPartyServiceOrderModelTests`
Expected: FAIL com `AttributeError`/`TypeError` para `ServiceType` ou os novos campos.

- [ ] **Step 3: Implementar enum e campos no modelo**

Em `supportdesk/models.py`:

```python
class ServiceType(models.TextChoices):
    INTERNAL = "internal", "Interno"
    THIRD_PARTY = "third_party", "Terceirizado"
```

Em `ServiceOrder`, adicionar:

```python
service_type = models.CharField(
    "tipo de servico", max_length=20,
    choices=ServiceType.choices, default=ServiceType.INTERNAL,
)
equipment = models.ForeignKey(
    "inventory.InventoryItem", on_delete=models.SET_NULL,
    null=True, blank=True, related_name="service_orders",
    verbose_name="equipamento",
)
supplier = models.ForeignKey(
    "organization.Supplier", on_delete=models.SET_NULL,
    null=True, blank=True, related_name="service_orders",
    verbose_name="terceiro / fornecedor",
)
service_value = models.DecimalField(
    "valor do servico (R$)", max_digits=12, decimal_places=2,
    null=True, blank=True,
)
has_warranty = models.BooleanField("teve garantia", default=False)
```

Alterar `attended_user` e `technician` para `null=True, blank=True`.

- [ ] **Step 4: Implementar `clean()` e `save()` condicionais**

Regras de `clean()`:

```python
if self.service_type == ServiceType.INTERNAL:
    if not self.attended_user_id:
        raise ValidationError({"attended_user": "Informe o usuario atendido para servicos internos."})
    if not self.technician_id:
        raise ValidationError({"technician": "Informe o tecnico responsavel para servicos internos."})
    if self.department_id and self.attended_user.department_id != self.department_id:
        raise ValidationError({"department": "O setor deve corresponder ao usuario atendido."})
    if self.branch_id and self.attended_user.branch_id != self.branch_id:
        raise ValidationError({"branch": "A filial deve corresponder ao usuario atendido."})
elif self.service_type == ServiceType.THIRD_PARTY:
    if not self.equipment_id:
        raise ValidationError({"equipment": "Informe o equipamento da manutencao."})
    if not self.supplier_id:
        raise ValidationError({"supplier": "Informe o terceiro/fornecedor responsavel."})
    if self.service_value is None:
        raise ValidationError({"service_value": "Informe o valor do servico."})
    if not self.department_id:
        raise ValidationError({"department": "Informe o setor do equipamento."})
    if not self.branch_id:
        raise ValidationError({"branch": "Informe a filial do equipamento."})
```

Manter a validação existente de `department.branches` no final.

Em `save()`, antes de `self.full_clean()`:

```python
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
```

- [ ] **Step 5: Gerar a migração e rodar os testes**

Run: `.venv/bin/python manage.py makemigrations supportdesk`
Expected: cria `0003_serviceorder_equipment_serviceorder_has_warranty_and_more.py`.

Run: `.venv/bin/python manage.py migrate`
Expected: aplica a migração sem erro.

Run: `.venv/bin/python manage.py test supportdesk.tests.ThirdPartyServiceOrderModelTests supportdesk.tests.ServiceOrderTests`
Expected: PASS.

- [ ] **Step 6: Rodar a suíte e commitar**

Run: `.venv/bin/python manage.py test`
Expected: PASS (24 testes antigos + novos).

```bash
git add supportdesk/models.py supportdesk/migrations/0003_serviceorder_equipment_serviceorder_has_warranty_and_more.py supportdesk/tests.py docs/superpowers/specs/2026-12-08-manutencao-terceiros-design.md docs/superpowers/plans/2026-12-08-manutencao-terceiros.md
git commit -m "feat: add third-party fields to service orders"
```

---

## Task 2: Formulário com validação condicional

**Files:**
- Modify: `supportdesk/forms.py:8-26`
- Test: `supportdesk/tests.py`

**Interfaces:**
- Consumes: campos de `ServiceOrder` da Task 1.
- Produces: `ServiceOrderForm` com os novos campos, `clean()` condicional e classe `searchable-select` em `attended_user`, `technician`, `equipment`, `supplier`.

- [ ] **Step 1: Escrever os testes de formulário que falham**

Adicionar `ServiceOrderFormTests` em `supportdesk/tests.py`, com um `base_data` válido de terceirizado (`service_datetime="2026-12-08T10:00"`, `status=ServiceStatus.DONE`) e os testes:

- `test_form_marks_people_and_equipment_selects_as_searchable`: para `attended_user`, `technician`, `equipment`, `supplier`, `"searchable-select" in form.fields[name].widget.attrs["class"]`.
- `test_form_rejects_internal_without_attended_user`: `service_type=INTERNAL`, usuário/técnico vazios; `form.errors` contém as duas chaves.
- `test_form_rejects_third_party_without_equipment`: `equipment=""`; `form.errors` contém `equipment`.
- `test_form_accepts_third_party_with_zero_value`: `service_value="0.00"`; `form.is_valid()` é `True`.

- [ ] **Step 2: Rodar os testes para ver falhar**

Run: `.venv/bin/python manage.py test supportdesk.tests.ServiceOrderFormTests`
Expected: FAIL porque o formulário ainda não tem os campos/classes.

- [ ] **Step 3: Atualizar `Meta.fields`, labels e widgets**

Em `supportdesk/forms.py`, usar a ordem:

```python
fields = [
    "service_type", "title", "short_description",
    "equipment", "supplier", "service_value", "has_warranty",
    "attended_user", "department", "branch", "technician",
    "service_datetime", "status", "solution_description",
]
```

Adicionar widgets:

```python
"attended_user": forms.Select(attrs={"class": "searchable-select"}),
"technician": forms.Select(attrs={"class": "searchable-select"}),
"equipment": forms.Select(attrs={"class": "searchable-select"}),
"supplier": forms.Select(attrs={"class": "searchable-select"}),
```

Labels/help_texts: “Tipo de Serviço”, “Equipamento”, “Terceiro / Fornecedor”, “Valor do Serviço (R$)”, “Teve Garantia?”, “Serviço Efetuado / Solução Aplicada”, e “(interno)” nos labels de usuário/técnico.

- [ ] **Step 4: Implementar `clean()` do formulário**

```python
def clean(self):
    cleaned = super().clean()
    service_type = cleaned.get("service_type")
    if service_type == ServiceType.INTERNAL:
        if not cleaned.get("attended_user"):
            self.add_error("attended_user", "Informe o usuario atendido para servicos internos.")
        if not cleaned.get("technician"):
            self.add_error("technician", "Informe o tecnico responsavel para servicos internos.")
    elif service_type == ServiceType.THIRD_PARTY:
        if not cleaned.get("equipment"):
            self.add_error("equipment", "Informe o equipamento da manutencao.")
        if not cleaned.get("supplier"):
            self.add_error("supplier", "Informe o terceiro/fornecedor responsavel.")
        if cleaned.get("service_value") is None:
            self.add_error("service_value", "Informe o valor do servico.")

    department = cleaned.get("department")
    branch = cleaned.get("branch")
    attended_user = cleaned.get("attended_user")
    if service_type == ServiceType.INTERNAL and attended_user:
        if department and attended_user.department_id != department.pk:
            self.add_error("department", "O setor deve corresponder ao usuario atendido.")
        if branch and attended_user.branch_id != branch.pk:
            self.add_error("branch", "A filial deve corresponder ao usuario atendido.")
    if department and branch and not department.branches.filter(pk=branch.pk).exists():
        self.add_error("branch", "A filial precisa estar habilitada para o setor informado.")
    return cleaned
```

Isso evita que uma combinação setor/filial inválida chegue ao `save()` e vire erro 500 no `full_clean()` do modelo. No `__init__`, ordenar querysets: equipamentos por nome/marca/modelo, fornecedores por `legal_name`, colaboradores por `full_name`.

- [ ] **Step 5: Rodar os testes e commitar**

Run: `.venv/bin/python manage.py test supportdesk.tests.ServiceOrderFormTests supportdesk.tests.ThirdPartyServiceOrderModelTests`
Expected: PASS.

```bash
git add supportdesk/forms.py supportdesk/tests.py
git commit -m "feat: validate internal and third-party service forms"
```

---

## Task 3: Lista e detalhe de serviços

**Files:**
- Modify: `supportdesk/views.py:10-101`
- Create: `templates/supportdesk/service_list.html`
- Modify: `templates/supportdesk/service_detail.html:1-50`
- Test: `supportdesk/tests.py`

**Interfaces:**
- Consumes: `ServiceOrder` e `ServiceOrderForm` das Tasks 1-2.
- Produces: `ServiceOrderListView` com filtros `q`, `service_type`, `status`; template de lista; detalhe com os novos campos.

- [ ] **Step 1: Escrever os testes de view que falham**

Criar `ServiceOrderViewTests` em `supportdesk/tests.py`, com usuário logado e as fixtures da Task 1. Testes:

- `test_service_list_shows_third_party_fields`: resposta contém “Notebook Dell” e “Assistencia XYZ”.
- `test_service_list_filters_by_service_type`: `?service_type=third_party` contém a OS terceirizada e não contém o título da interna.
- `test_service_detail_shows_third_party_fields`: contém “Terceirizado”, “Assistencia XYZ” e “R$ 450,00”.
- `test_detail_renders_internal_service_without_value`: status 200 e contém “—”.
- `test_detail_renders_after_equipment_deletion`: apaga o equipamento e a resposta continua 200.

- [ ] **Step 2: Rodar os testes para ver falhar**

Run: `.venv/bin/python manage.py test supportdesk.tests.ServiceOrderViewTests`
Expected: FAIL porque a lista ainda usa o template genérico e o detalhe não mostra os campos.

- [ ] **Step 3: Implementar `ServiceOrderListView` e `ServiceOrderDetailView`**

Em `supportdesk/views.py`, importar `Q` e `ServiceStatus`/`ServiceType`. Na lista:

```python
template_name = "supportdesk/service_list.html"

def get_queryset(self):
    qs = ServiceOrder.objects.select_related(
        "attended_user", "department", "branch", "technician", "equipment", "supplier",
    )
    q = self.request.GET.get("q", "").strip()
    service_type = self.request.GET.get("service_type", "").strip()
    status = self.request.GET.get("status", "").strip()
    if q:
        qs = qs.filter(
            Q(title__icontains=q) | Q(short_description__icontains=q)
            | Q(solution_description__icontains=q)
            | Q(attended_user__full_name__icontains=q)
            | Q(technician__full_name__icontains=q)
            | Q(supplier__legal_name__icontains=q)
            | Q(equipment__name__icontains=q)
            | Q(equipment__serial_number__icontains=q)
        )
    if service_type:
        qs = qs.filter(service_type=service_type)
    if status:
        qs = qs.filter(status=status)
    return qs

def get_context_data(self, **kwargs):
    context = super().get_context_data(**kwargs)
    context["service_types"] = ServiceType.choices
    context["status_choices"] = ServiceStatus.choices
    context["q"] = self.request.GET.get("q", "").strip()
    context["selected_service_type"] = self.request.GET.get("service_type", "").strip()
    context["selected_status"] = self.request.GET.get("status", "").strip()
    return context
```

No detalhe, ampliar o `select_related` com `equipment` e `supplier`.

- [ ] **Step 4: Criar a lista e atualizar o detalhe**

`templates/supportdesk/service_list.html`: tabela com Título/Tipo, Equipamento/Terceiro (ou Usuário/Técnico), Setor/Filial, Data, Valor, Garantia, Status e Ações; filtros `q`, `service_type`, `status` preservando os valores; `colspan` correto no estado vazio.

`service_detail.html`: carregar `{% load core_extras %}` e exibir tipo, equipamento, fornecedor, valor (`currency`), garantia e “—” para usuário/técnico/equipamento ausentes.

- [ ] **Step 5: Rodar os testes e commitar**

Run: `.venv/bin/python manage.py test supportdesk.tests.ServiceOrderViewTests`
Expected: PASS.

```bash
git add supportdesk/views.py templates/supportdesk/service_list.html templates/supportdesk/service_detail.html supportdesk/tests.py
git commit -m "feat: show third-party maintenance in service list and detail"
```

---

## Task 4: Tom Select nos selects de pessoa

**Files:**
- Modify: `templates/base.html:1-63`
- Modify: `kanban/forms.py:7-27`
- Modify: `inventory/forms.py:8-48,137-166`
- Modify: `supportdesk/forms.py:29-43`
- Test: `core/tests.py`, `kanban/tests.py`, `inventory/tests.py`, `supportdesk/tests.py`

**Interfaces:**
- Consumes: formulários existentes.
- Produces: Tom Select 2.7.0 no `base.html`; classe `searchable-select` em `assignee`, `assigned_employee`, `employee`, `item`, `attended_user`, `technician`, `equipment`, `supplier`.

- [ ] **Step 1: Escrever os testes que falham**

- `core/tests.py`: `test_base_template_includes_tom_select` — dashboard contém `tom-select@2.7.0` e `searchable-select`.
- `kanban/tests.py`: `test_assignee_is_searchable` — classe presente em `KanbanTaskForm()["assignee"].field.widget.attrs`.
- `inventory/tests.py`: `test_inventory_people_selects_are_searchable` — classe em `InventoryItemForm()["assigned_employee"]` e `AssignEmployeeForm()["employee"]`.
- `supportdesk/tests.py`: `test_item_usage_select_is_searchable` — classe em `ServiceOrderItemUsageForm()["item"]`.

- [ ] **Step 2: Rodar os testes para ver falhar**

Run: `.venv/bin/python manage.py test core.tests kanban.tests inventory.tests supportdesk.tests`
Expected: FAIL porque o CDN/classe ainda não existem.

- [ ] **Step 3: Adicionar Tom Select ao `base.html`**

No `<head>`:

```html
<link href="https://cdn.jsdelivr.net/npm/tom-select@2.7.0/dist/css/tom-select.css" rel="stylesheet">
```

Antes de `</body>`:

```html
<script src="https://cdn.jsdelivr.net/npm/tom-select@2.7.0/dist/js/tom-select.complete.min.js"></script>
<script>
    document.addEventListener("DOMContentLoaded", function () {
        if (typeof TomSelect === "undefined") return;
        document.querySelectorAll("select.searchable-select").forEach(function (element) {
            new TomSelect(element, {
                allowEmptyOption: true,
                maxOptions: 1000,
                sortField: { field: "text", direction: "asc" },
            });
        });
    });
</script>
```

- [ ] **Step 4: Aplicar a classe nos formulários**

Em `kanban/forms.py`: `"assignee": forms.Select(attrs={"class": "searchable-select"})`.
Em `inventory/forms.py`: `InventoryItemForm.Meta.widgets["assigned_employee"]` e `AssignEmployeeForm.employee.widget`.
Em `supportdesk/forms.py`: `ServiceOrderItemUsageForm.Meta.widgets["item"]`.
O `ServiceOrderForm` já recebeu as classes na Task 2.

- [ ] **Step 5: Rodar os testes e commitar**

Run: `.venv/bin/python manage.py test core.tests kanban.tests inventory.tests supportdesk.tests`
Expected: PASS.

```bash
git add templates/base.html kanban/forms.py inventory/forms.py supportdesk/forms.py core/tests.py kanban/tests.py inventory/tests.py supportdesk/tests.py
git commit -m "feat: add searchable person selects with Tom Select"
```

---

## Task 5: Comportamento condicional do formulário e metadata do equipamento

**Files:**
- Modify: `templates/shared/object_form.html:18-33`
- Modify: `templates/supportdesk/service_form.html:1-31`
- Modify: `inventory/views.py` (adicionar `item_metadata`)
- Modify: `inventory/urls.py:42-46`
- Test: `inventory/tests.py`, `supportdesk/tests.py`

**Interfaces:**
- Consumes: `InventoryItem`, `employee_metadata` existente.
- Produces: endpoint `inventory:item-metadata` (`/estoque/<pk>/metadata/`) com `branch_id`, `branch_name`, `department_id`, `department_name`; atributos `data-field` no formulário compartilhado; JS que alterna blocos internos/terceirizados e preenche setor/filial.

- [ ] **Step 1: Escrever os testes que falham**

- `inventory/tests.py` — `ItemMetadataTests.test_item_metadata_returns_branch_and_department`: com usuário logado, GET no endpoint retorna 200 e os IDs de filial/setor do colaborador vinculado ao item.
- `supportdesk/tests.py` — `ServiceOrderViewTests.test_service_form_renders_conditional_field_hooks`: GET em `supportdesk:service-create` contém `id="id_service_type"`, `data-field="attended_user"`, `data-field="equipment"` e `syncEquipmentMetadata`.

- [ ] **Step 2: Rodar os testes para ver falhar**

Run: `.venv/bin/python manage.py test inventory.tests.ItemMetadataTests supportdesk.tests.ServiceOrderViewTests.test_service_form_renders_conditional_field_hooks`
Expected: FAIL porque a rota/atributos ainda não existem.

- [ ] **Step 3: Implementar o endpoint de metadata**

Em `inventory/views.py`:

```python
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET

@login_required
@require_GET
def item_metadata(request, pk: int):
    item = get_object_or_404(
        InventoryItem.objects.select_related("branch", "assigned_employee__department"),
        pk=pk,
    )
    employee = item.assigned_employee
    return JsonResponse({
        "branch_id": item.branch_id,
        "branch_name": item.branch.name,
        "department_id": employee.department_id if employee else None,
        "department_name": employee.department.name if employee else "",
    })
```

Adicionar em `inventory/urls.py`:

```python
path("<int:pk>/metadata/", views.item_metadata, name="item-metadata"),
```

- [ ] **Step 4: Adicionar `data-field` e o JS do formulário**

Em `templates/shared/object_form.html`, no `div` externo de cada campo visível, adicionar `data-field="{{ field.name }}"`.

Substituir o script de `templates/supportdesk/service_form.html` por:

```html
<script>
    const serviceTypeField = document.getElementById("id_service_type");
    const attendedUserField = document.getElementById("id_attended_user");
    const equipmentField = document.getElementById("id_equipment");
    const departmentField = document.getElementById("id_department");
    const branchField = document.getElementById("id_branch");

    async function syncEmployeeMetadata() {
        if (!attendedUserField || !attendedUserField.value) return;
        const response = await fetch(`/organizacao/colaboradores/${attendedUserField.value}/metadata/`);
        if (!response.ok) return;
        const payload = await response.json();
        if (departmentField) departmentField.value = payload.department_id;
        if (branchField) branchField.value = payload.branch_id;
    }

    async function syncEquipmentMetadata() {
        if (!equipmentField || !equipmentField.value) return;
        const response = await fetch(`/estoque/${equipmentField.value}/metadata/`);
        if (!response.ok) return;
        const payload = await response.json();
        if (departmentField && payload.department_id) departmentField.value = payload.department_id;
        if (branchField) branchField.value = payload.branch_id;
    }

    function updateServiceTypeFields() {
        const isThirdParty = serviceTypeField && serviceTypeField.value === "third_party";
        document.querySelectorAll('[data-field="attended_user"], [data-field="technician"]').forEach(function (el) {
            el.classList.toggle("hidden", isThirdParty);
        });
        document.querySelectorAll('[data-field="equipment"], [data-field="supplier"], [data-field="service_value"], [data-field="has_warranty"]').forEach(function (el) {
            el.classList.toggle("hidden", !isThirdParty);
        });
    }

    serviceTypeField?.addEventListener("change", updateServiceTypeFields);
    attendedUserField?.addEventListener("change", syncEmployeeMetadata);
    equipmentField?.addEventListener("change", syncEquipmentMetadata);

    window.addEventListener("load", function () {
        updateServiceTypeFields();
        attendedUserField?.tomselect?.on("change", syncEmployeeMetadata);
        equipmentField?.tomselect?.on("change", syncEquipmentMetadata);
        serviceTypeField?.tomselect?.on("change", updateServiceTypeFields);
    });
</script>
```

- [ ] **Step 5: Rodar os testes e commitar**

Run: `.venv/bin/python manage.py test inventory.tests.ItemMetadataTests supportdesk.tests.ServiceOrderViewTests`
Expected: PASS.

```bash
git add templates/shared/object_form.html templates/supportdesk/service_form.html inventory/views.py inventory/urls.py inventory/tests.py supportdesk/tests.py
git commit -m "feat: toggle service type fields and autofill equipment metadata"
```

---

## Task 6: Dashboard, admin, documentação e verificação final

**Files:**
- Modify: `core/views.py:109-112`
- Modify: `templates/core/dashboard.html:89-121`
- Modify: `supportdesk/admin.py:11-16`
- Modify: `AGENTS.md`
- Test: `supportdesk/tests.py`

**Interfaces:**
- Consumes: tudo das Tasks 1-5.
- Produces: dashboard com fallback para terceirizado, admin atualizado e AGENTS.md coerente.

- [ ] **Step 1: Escrever o teste do dashboard que falha**

`ServiceOrderDashboardTests.test_dashboard_shows_third_party_equipment`: com usuário logado e uma OS terceirizada com equipamento “Notebook Dell”, GET no dashboard contém “Notebook Dell”.

- [ ] **Step 2: Rodar o teste para ver falhar**

Run: `.venv/bin/python manage.py test supportdesk.tests.ServiceOrderDashboardTests`
Expected: FAIL porque o dashboard só mostra `attended_user`/`technician`.

- [ ] **Step 3: Atualizar dashboard**

Em `core/views.py`, adicionar `equipment` e `supplier` ao `select_related` de `recent_service_orders`.

Em `templates/core/dashboard.html`, trocar as colunas “Usuario” e “Tecnico” por “Usuario / Equipamento” e “Tecnico / Terceiro”, usando `{% if service.service_type == "third_party" %}` para exibir `equipment`/`supplier` e `{% else %}` para `attended_user`/`technician`. Ajustar o `colspan` do estado vazio.

- [ ] **Step 4: Atualizar admin e AGENTS.md**

Em `supportdesk/admin.py`: incluir `service_type`, `equipment`, `supplier` em `list_display`; `service_type` e `has_warranty` em `list_filter`; `supplier__legal_name`, `equipment__name`, `equipment__serial_number` em `search_fields`.

Em `AGENTS.md`: remover a seção “Trabalho pendente: manutenção por terceiros”; atualizar o bullet de `supportdesk`; adicionar as regras interno/terceirizado, o Tom Select e o endpoint `inventory:item-metadata`; atualizar a contagem de testes para o total exibido pela suíte.

- [ ] **Step 5: Verificação final**

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test
```

Expected: `check` sem issues; nenhuma migração pendente; suíte completa PASS.

- [ ] **Step 6: Commitar**

```bash
git add core/views.py templates/core/dashboard.html supportdesk/admin.py AGENTS.md supportdesk/tests.py
git commit -m "feat: finish third-party maintenance dashboard and docs"
```
