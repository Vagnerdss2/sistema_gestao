from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect

from core.views import AppDetailView, AppFormPageView, AppListView
from supportdesk.forms import ServiceOrderForm, ServiceOrderItemUsageFormSet
from supportdesk.models import ServiceOrder, ServiceStatus, ServiceType
from supportdesk.services import process_service_item_usages


class ServiceOrderListView(AppListView):
    """
    Listagem de todas as Ordens de Serviço e Atendimentos de TI registrados no sistema.

    Carrega previamente usuário atendido, setor, filial, técnico, equipamento e
    terceiro, e permite filtrar por texto, tipo de serviço e status.
    """
    model = ServiceOrder
    template_name = "supportdesk/service_list.html"
    page_title = "Servicos Executados"
    page_description = "Registro de atendimentos internos e manutencoes terceirizadas."
    create_url_name = "supportdesk:service-create"
    update_url_name = "supportdesk:service-update"
    detail_url_name = "supportdesk:service-detail"

    def get_queryset(self):
        qs = ServiceOrder.objects.select_related(
            "attended_user",
            "department",
            "branch",
            "technician",
            "equipment",
            "supplier",
        )
        q = self.request.GET.get("q", "").strip()
        service_type = self.request.GET.get("service_type", "").strip()
        status = self.request.GET.get("status", "").strip()

        if q:
            qs = qs.filter(
                Q(title__icontains=q)
                | Q(short_description__icontains=q)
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


class ServiceOrderCreateView(AppFormPageView):
    """
    Criação de nova Ordem de Serviço com suporte a múltiplos itens/peças (Formset).
    
    Ao submeter com sucesso:
    1. Salva a OS no banco.
    2. Salva os itens/peças associados no formset.
    3. Executa a baixa automática de estoque para insumos consumidos via process_service_item_usages.
    """
    template_name = "supportdesk/service_form.html"
    page_title = "Nova Ordem de Servico"
    page_description = "Registre o atendimento e os itens envolvidos."
    cancel_url_name = "supportdesk:service-list"

    def get(self, request, *args, **kwargs):
        form = ServiceOrderForm()
        formset = ServiceOrderItemUsageFormSet()
        return self.render_to_response(self.get_context_data(form=form, formset=formset))

    def post(self, request, *args, **kwargs):
        form = ServiceOrderForm(request.POST)

        if request.POST.get("service_type") == ServiceType.THIRD_PARTY:
            if form.is_valid():
                with transaction.atomic():
                    form.save()
                return redirect("supportdesk:service-list")
            return self.render_to_response(self.get_context_data(form=form))

        formset = ServiceOrderItemUsageFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                service_order = form.save()
                formset.instance = service_order
                formset.save()
                process_service_item_usages(service_order)
            return redirect("supportdesk:service-list")
        return self.render_to_response(self.get_context_data(form=form, formset=formset))


class ServiceOrderUpdateView(ServiceOrderCreateView):
    """
    Edição de uma Ordem de Serviço existente e seus respectivos itens utilizados.
    """
    page_title = "Editar Ordem de Servico"
    page_description = "Atualize o atendimento e os itens vinculados."

    def get(self, request, *args, **kwargs):
        service_order = ServiceOrder.objects.get(pk=kwargs["pk"])
        form = ServiceOrderForm(instance=service_order)
        formset = ServiceOrderItemUsageFormSet(instance=service_order)
        return self.render_to_response(
            self.get_context_data(form=form, formset=formset, service_order=service_order)
        )

    def post(self, request, *args, **kwargs):
        service_order = ServiceOrder.objects.get(pk=kwargs["pk"])
        form = ServiceOrderForm(request.POST, instance=service_order)

        if request.POST.get("service_type") == ServiceType.THIRD_PARTY:
            if form.is_valid():
                with transaction.atomic():
                    form.save()
                return redirect("supportdesk:service-list")
            return self.render_to_response(
                self.get_context_data(form=form, service_order=service_order)
            )

        formset = ServiceOrderItemUsageFormSet(request.POST, instance=service_order)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                service_order = form.save()
                formset.instance = service_order
                formset.save()
                process_service_item_usages(service_order)
            return redirect("supportdesk:service-list")
        return self.render_to_response(
            self.get_context_data(form=form, formset=formset, service_order=service_order)
        )


class ServiceOrderDetailView(AppDetailView):
    """
    Detalhamento completo de uma Ordem de Serviço, diagnóstico, solução aplicada e peças utilizadas.
    """
    model = ServiceOrder
    queryset = ServiceOrder.objects.select_related(
        "attended_user",
        "department",
        "branch",
        "technician",
        "equipment",
        "supplier",
    ).prefetch_related("item_usages__item")
    page_title = "Detalhes do Servico"
    list_url_name = "supportdesk:service-list"
    template_name = "supportdesk/service_detail.html"

