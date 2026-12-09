from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from inventory.models import InventoryItem, InventoryStatus
from organization.models import Branch, Department, Employee, EquipmentCategory, Supplier
from supportdesk.forms import ServiceOrderForm, ServiceOrderItemUsageForm
from supportdesk.models import (
    ServiceItemUsageType,
    ServiceOrder,
    ServiceOrderItemUsage,
    ServiceStatus,
    ServiceType,
)
from supportdesk.services import process_service_item_usages


class ServiceOrderTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Matriz", code="MTZ", city="Sao Paulo", state="SP")
        self.department = Department.objects.create(name="TI")
        self.department.branches.set([self.branch])
        self.employee = Employee.objects.create(
            full_name="Paula Nunes",
            email="paula@example.com",
            job_title="Analista",
            department=self.department,
            branch=self.branch,
        )
        self.technician = Employee.objects.create(
            full_name="Leo Silva",
            email="leo@example.com",
            job_title="Tecnico",
            department=self.department,
            branch=self.branch,
        )
        self.category = EquipmentCategory.objects.create(name="Perifericos")
        self.item = InventoryItem.objects.create(
            name="Mouse USB",
            category=self.category,
            branch=self.branch,
            quantity=10,
        )

    def test_service_usage_consumes_stock(self):
        service_order = ServiceOrder.objects.create(
            title="Troca de mouse",
            short_description="Substituicao de periferico",
            solution_description="Mouse antigo com defeito foi substituido.",
            attended_user=self.employee,
            department=self.department,
            branch=self.branch,
            technician=self.technician,
            service_datetime=timezone.make_aware(datetime(2026, 7, 21, 10, 0)),
        )
        ServiceOrderItemUsage.objects.create(
            service_order=service_order,
            item=self.item,
            usage_type=ServiceItemUsageType.PART,
            quantity=2,
        )

        process_service_item_usages(service_order)

        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 8)


class ThirdPartyServiceOrderModelTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Matriz", code="MTZ", city="Sao Paulo", state="SP")
        self.other_branch = Branch.objects.create(name="Filial 2", code="FL2", city="Campinas", state="SP")
        self.department = Department.objects.create(name="TI")
        self.department.branches.set([self.branch])
        self.employee = Employee.objects.create(
            full_name="Paula Nunes",
            email="paula@example.com",
            job_title="Analista",
            department=self.department,
            branch=self.branch,
        )
        self.technician = Employee.objects.create(
            full_name="Leo Silva",
            email="leo@example.com",
            job_title="Tecnico",
            department=self.department,
            branch=self.branch,
        )
        self.supplier = Supplier.objects.create(
            legal_name="Assistencia XYZ",
            cnpj="12.345.678/0001-90",
        )
        self.category = EquipmentCategory.objects.create(name="Notebooks")
        self.equipment = InventoryItem.objects.create(
            name="Notebook Dell",
            category=self.category,
            branch=self.branch,
            assigned_employee=self.employee,
            quantity=1,
            status=InventoryStatus.IN_USE,
        )
        self.service_datetime = timezone.make_aware(datetime(2026, 12, 8, 10, 0))

    def _third_party_data(self, **overrides):
        data = {
            "title": "Manutencao do notebook",
            "short_description": "Troca de placa",
            "solution_description": "Placa substituida pela assistencia.",
            "service_type": ServiceType.THIRD_PARTY,
            "equipment": self.equipment,
            "supplier": self.supplier,
            "service_value": Decimal("450.00"),
            "has_warranty": True,
            "department": self.department,
            "branch": self.branch,
            "service_datetime": self.service_datetime,
        }
        data.update(overrides)
        return data

    def test_internal_service_defaults_to_internal(self):
        service = ServiceOrder.objects.create(
            title="Atendimento interno",
            short_description="x",
            solution_description="y",
            attended_user=self.employee,
            technician=self.technician,
            department=self.department,
            branch=self.branch,
            service_datetime=self.service_datetime,
        )
        self.assertEqual(service.service_type, ServiceType.INTERNAL)

    def test_internal_service_requires_attended_user_and_technician(self):
        with self.assertRaises(ValidationError) as ctx:
            ServiceOrder.objects.create(
                title="Sem usuario",
                short_description="x",
                solution_description="y",
                department=self.department,
                branch=self.branch,
                service_datetime=self.service_datetime,
            )
        self.assertIn("attended_user", ctx.exception.message_dict)
        self.assertIn("technician", ctx.exception.message_dict)

    def test_third_party_service_requires_equipment_supplier_and_value(self):
        with self.assertRaises(ValidationError) as ctx:
            ServiceOrder.objects.create(
                **self._third_party_data(
                    equipment=None,
                    supplier=None,
                    service_value=None,
                )
            )
        for field in ("equipment", "supplier", "service_value"):
            self.assertIn(field, ctx.exception.message_dict)

    def test_third_party_service_accepts_zero_value_and_warranty(self):
        service = ServiceOrder.objects.create(
            **self._third_party_data(service_value=Decimal("0.00"), has_warranty=True)
        )
        self.assertEqual(service.service_value, Decimal("0.00"))
        self.assertTrue(service.has_warranty)
        self.assertIsNone(service.attended_user)
        self.assertIsNone(service.technician)

    def test_third_party_service_autofills_branch_and_department_from_equipment(self):
        service = ServiceOrder.objects.create(
            **self._third_party_data(department=None, branch=None)
        )
        self.assertEqual(service.branch, self.branch)
        self.assertEqual(service.department, self.department)

    def test_third_party_without_assigned_employee_uses_manual_department(self):
        stock_item = InventoryItem.objects.create(
            name="Monitor LG",
            category=self.category,
            branch=self.branch,
            quantity=1,
        )
        service = ServiceOrder.objects.create(
            **self._third_party_data(equipment=stock_item)
        )
        self.assertEqual(service.department, self.department)
        self.assertEqual(service.branch, self.branch)

    def test_third_party_rejects_branch_not_enabled_for_department(self):
        with self.assertRaises(ValidationError) as ctx:
            ServiceOrder.objects.create(
                **self._third_party_data(branch=self.other_branch)
            )
        self.assertIn("branch", ctx.exception.message_dict)

    def test_equipment_deletion_preserves_third_party_service(self):
        service = ServiceOrder.objects.create(**self._third_party_data())
        self.equipment.delete()
        service.refresh_from_db()
        self.assertIsNone(service.equipment)

    def test_third_party_service_can_be_resaved_after_equipment_and_supplier_deletion(self):
        service = ServiceOrder.objects.create(**self._third_party_data())
        self.equipment.delete()
        self.supplier.delete()
        service.refresh_from_db()

        service.status = ServiceStatus.IN_PROGRESS
        service.save()
        service.refresh_from_db()

        self.assertIsNone(service.equipment)
        self.assertIsNone(service.supplier)
        self.assertEqual(service.status, ServiceStatus.IN_PROGRESS)

    def test_third_party_service_rejects_negative_value(self):
        with self.assertRaises(ValidationError) as ctx:
            ServiceOrder.objects.create(
                **self._third_party_data(service_value=Decimal("-10.00"))
            )
        self.assertIn("service_value", ctx.exception.message_dict)

    def test_third_party_stock_equipment_requires_manual_department(self):
        stock_item = InventoryItem.objects.create(
            name="Monitor LG",
            category=self.category,
            branch=self.branch,
            quantity=1,
        )
        with self.assertRaises(ValidationError) as ctx:
            ServiceOrder.objects.create(
                **self._third_party_data(equipment=stock_item, department=None)
            )
        self.assertIn("department", ctx.exception.message_dict)


class ServiceOrderFormTests(TestCase):
    def setUp(self):
        self.branch = Branch.objects.create(name="Matriz", code="MTZ", city="Sao Paulo", state="SP")
        self.department = Department.objects.create(name="TI")
        self.department.branches.set([self.branch])
        self.employee = Employee.objects.create(
            full_name="Paula Nunes",
            job_title="Analista",
            department=self.department,
            branch=self.branch,
        )
        self.technician = Employee.objects.create(
            full_name="Leo Silva",
            job_title="Tecnico",
            department=self.department,
            branch=self.branch,
        )
        self.supplier = Supplier.objects.create(
            legal_name="Assistencia XYZ",
            cnpj="12.345.678/0001-90",
        )
        self.category = EquipmentCategory.objects.create(name="Notebooks")
        self.equipment = InventoryItem.objects.create(
            name="Notebook Dell",
            category=self.category,
            branch=self.branch,
            assigned_employee=self.employee,
            quantity=1,
            status=InventoryStatus.IN_USE,
        )
        self.base_data = {
            "title": "Manutencao",
            "short_description": "x",
            "solution_description": "y",
            "service_type": ServiceType.THIRD_PARTY,
            "equipment": self.equipment.pk,
            "supplier": self.supplier.pk,
            "service_value": "450.00",
            "has_warranty": "on",
            "department": self.department.pk,
            "branch": self.branch.pk,
            "service_datetime": "2026-12-08T10:00",
            "status": ServiceStatus.DONE,
        }

    def test_form_marks_people_and_equipment_selects_as_searchable(self):
        form = ServiceOrderForm()
        for name in ("attended_user", "technician", "equipment", "supplier"):
            self.assertIn("searchable-select", form.fields[name].widget.attrs.get("class", ""))

    def test_form_rejects_internal_without_attended_user(self):
        data = {
            **self.base_data,
            "service_type": ServiceType.INTERNAL,
            "attended_user": "",
            "technician": "",
        }
        form = ServiceOrderForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn(
            "Informe o usuario atendido para servicos internos.",
            form.errors["attended_user"],
        )
        self.assertIn(
            "Informe o tecnico responsavel para servicos internos.",
            form.errors["technician"],
        )

    def test_form_rejects_third_party_without_equipment(self):
        data = {**self.base_data, "equipment": ""}
        form = ServiceOrderForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("equipment", form.errors)

    def test_form_accepts_third_party_with_zero_value(self):
        data = {**self.base_data, "service_value": "0.00"}
        form = ServiceOrderForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)

    def test_item_usage_select_is_searchable(self):
        self.assertIn(
            "searchable-select",
            ServiceOrderItemUsageForm()["item"].field.widget.attrs.get("class", ""),
        )

    def test_form_rejects_negative_value(self):
        data = {**self.base_data, "service_value": "-10.00"}
        form = ServiceOrderForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn("service_value", form.errors)

    def test_form_accepts_valid_internal_service(self):
        data = {
            **self.base_data,
            "service_type": ServiceType.INTERNAL,
            "attended_user": self.employee.pk,
            "technician": self.technician.pk,
            "equipment": "",
            "supplier": "",
            "service_value": "",
        }
        form = ServiceOrderForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)


class ServiceOrderViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="tester", password="secret")
        self.client.force_login(self.user)

        self.branch = Branch.objects.create(name="Matriz", code="MTZ", city="Sao Paulo", state="SP")
        self.department = Department.objects.create(name="TI")
        self.department.branches.set([self.branch])
        self.employee = Employee.objects.create(
            full_name="Paula Nunes",
            job_title="Analista",
            department=self.department,
            branch=self.branch,
        )
        self.technician = Employee.objects.create(
            full_name="Leo Silva",
            job_title="Tecnico",
            department=self.department,
            branch=self.branch,
        )
        self.supplier = Supplier.objects.create(
            legal_name="Assistencia XYZ",
            cnpj="12.345.678/0001-90",
        )
        self.category = EquipmentCategory.objects.create(name="Notebooks")
        self.equipment = InventoryItem.objects.create(
            name="Notebook Dell",
            category=self.category,
            branch=self.branch,
            assigned_employee=self.employee,
            quantity=1,
            status=InventoryStatus.IN_USE,
        )
        self.third_party = ServiceOrder.objects.create(
            title="Manutencao do notebook",
            short_description="Troca de placa",
            solution_description="Placa substituida pela assistencia.",
            service_type=ServiceType.THIRD_PARTY,
            equipment=self.equipment,
            supplier=self.supplier,
            service_value=Decimal("450.00"),
            has_warranty=True,
            service_datetime=timezone.make_aware(datetime(2026, 12, 8, 10, 0)),
        )
        self.internal = ServiceOrder.objects.create(
            title="Atendimento interno",
            short_description="Suporte",
            solution_description="Resolvido.",
            attended_user=self.employee,
            technician=self.technician,
            department=self.department,
            branch=self.branch,
            service_datetime=timezone.make_aware(datetime(2026, 12, 7, 10, 0)),
        )

    def test_service_list_shows_third_party_fields(self):
        response = self.client.get(reverse("supportdesk:service-list"))
        self.assertContains(response, "Notebook Dell")
        self.assertContains(response, "Assistencia XYZ")

    def test_service_list_filters_by_service_type(self):
        response = self.client.get(
            reverse("supportdesk:service-list"),
            {"service_type": "third_party"},
        )
        self.assertContains(response, "Manutencao do notebook")
        self.assertNotContains(response, "Atendimento interno")

    def test_service_detail_shows_third_party_fields(self):
        response = self.client.get(
            reverse("supportdesk:service-detail", args=[self.third_party.pk])
        )
        self.assertContains(response, "Terceirizado")
        self.assertContains(response, "Assistencia XYZ")
        self.assertContains(response, "R$ 450,00")

    def test_detail_renders_internal_service_without_value(self):
        response = self.client.get(
            reverse("supportdesk:service-detail", args=[self.internal.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "—")

    def test_detail_renders_after_equipment_deletion(self):
        self.equipment.delete()
        response = self.client.get(
            reverse("supportdesk:service-detail", args=[self.third_party.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.context["object"].equipment)
        self.assertContains(response, "Equipamento")
        self.assertContains(response, "—")

    def test_service_list_renders_after_equipment_and_supplier_deletion(self):
        self.equipment.delete()
        self.supplier.delete()
        response = self.client.get(reverse("supportdesk:service-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Equipamento não informado")
        self.assertContains(response, "Terceiro não informado")

    def test_service_edit_form_renders_datetime_for_html_input(self):
        response = self.client.get(
            reverse("supportdesk:service-update", args=[self.third_party.pk])
        )
        self.assertContains(response, 'value="2026-12-08T10:00"')

    def test_service_form_renders_conditional_field_hooks(self):
        response = self.client.get(reverse("supportdesk:service-create"))
        self.assertContains(response, 'id="id_service_type"')
        self.assertContains(response, 'data-field="attended_user"')
        self.assertContains(response, 'data-field="equipment"')
        self.assertContains(response, "syncEquipmentMetadata")

    def test_service_form_marks_items_section_for_conditional_hide(self):
        response = self.client.get(reverse("supportdesk:service-create"))
        self.assertContains(response, "data-formset-section")
        self.assertContains(response, "formsetSection")

    def test_create_third_party_service_ignores_item_usages(self):
        data = {
            "service_type": ServiceType.THIRD_PARTY,
            "title": "Manutencao sem itens",
            "short_description": "Troca de placa",
            "solution_description": "Placa trocada.",
            "equipment": self.equipment.pk,
            "supplier": self.supplier.pk,
            "service_value": "100.00",
            "department": self.department.pk,
            "branch": self.branch.pk,
            "service_datetime": "2026-12-08T12:00",
            "status": ServiceStatus.DONE,
        }
        response = self.client.post(reverse("supportdesk:service-create"), data)
        self.assertEqual(response.status_code, 302)
        service = ServiceOrder.objects.get(title="Manutencao sem itens")
        self.assertEqual(service.service_type, ServiceType.THIRD_PARTY)
        self.assertFalse(service.item_usages.exists())

    def test_create_internal_service_with_item_usage(self):
        data = {
            "service_type": ServiceType.INTERNAL,
            "title": "Atendimento com peca",
            "short_description": "Troca",
            "solution_description": "Peca trocada.",
            "attended_user": self.employee.pk,
            "technician": self.technician.pk,
            "department": self.department.pk,
            "branch": self.branch.pk,
            "service_datetime": "2026-12-08T11:00",
            "status": ServiceStatus.DONE,
            "item_usages-TOTAL_FORMS": "1",
            "item_usages-INITIAL_FORMS": "0",
            "item_usages-MIN_NUM_FORMS": "0",
            "item_usages-MAX_NUM_FORMS": "1000",
            "item_usages-0-item": self.equipment.pk,
            "item_usages-0-usage_type": "part",
            "item_usages-0-quantity": "1",
        }
        response = self.client.post(reverse("supportdesk:service-create"), data)
        self.assertEqual(response.status_code, 302)
        service = ServiceOrder.objects.get(title="Atendimento com peca")
        self.assertEqual(service.item_usages.count(), 1)


class ServiceOrderDashboardTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="dashboard", password="secret")
        self.client.force_login(self.user)

        self.branch = Branch.objects.create(name="Matriz", code="MTZ", city="Sao Paulo", state="SP")
        self.department = Department.objects.create(name="TI")
        self.department.branches.set([self.branch])
        self.employee = Employee.objects.create(
            full_name="Paula Nunes",
            job_title="Analista",
            department=self.department,
            branch=self.branch,
        )
        self.supplier = Supplier.objects.create(
            legal_name="Assistencia XYZ",
            cnpj="12.345.678/0001-90",
        )
        self.category = EquipmentCategory.objects.create(name="Notebooks")
        self.equipment = InventoryItem.objects.create(
            name="Notebook Dell",
            category=self.category,
            branch=self.branch,
            assigned_employee=self.employee,
            quantity=1,
            status=InventoryStatus.IN_USE,
        )
        ServiceOrder.objects.create(
            title="Manutencao do notebook",
            short_description="Troca de placa",
            solution_description="Placa substituida pela assistencia.",
            service_type=ServiceType.THIRD_PARTY,
            equipment=self.equipment,
            supplier=self.supplier,
            service_value=Decimal("450.00"),
            has_warranty=True,
            service_datetime=timezone.make_aware(datetime(2026, 12, 8, 10, 0)),
        )

    def test_dashboard_shows_third_party_equipment(self):
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Notebook Dell")

    def test_dashboard_renders_after_equipment_and_supplier_deletion(self):
        self.equipment.delete()
        self.supplier.delete()
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "—")
