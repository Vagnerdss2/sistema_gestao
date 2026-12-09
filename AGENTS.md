# AGENTS.md

Sistema interno de gestão de TI em Django, com templates server-side e Tailwind via CDN. Interface, mensagens e docstrings em pt-BR. `config/` é o projeto Django; cada pasta na raiz é um app de domínio (não é monorepo).

## Comandos

Use o venv que já existe no repositório:

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py test
DJANGO_DEBUG=True .venv/bin/python manage.py runserver
.venv/bin/python manage.py makemigrations <app>
.venv/bin/python manage.py migrate
.venv/bin/python manage.py makemigrations --check --dry-run
```

Teste único:

```bash
.venv/bin/python manage.py test inventory.tests.InventoryFeatureTests.test_quick_stock_entry_reusing_registered_item
```

Não há lint, formatador, typecheck, CI ou pre-commit configurados. A verificação é `manage.py check` + suíte (62 testes).

## Ambiente

- `DJANGO_DEBUG` é `False` por padrão. Sem `DJANGO_DEBUG=True`, o `runserver` não serve `media/`/`static/` (o CSS vem do CDN do Tailwind).
- SQLite (`db.sqlite3`, não versionado) por padrão; PostgreSQL se `POSTGRES_DB` estiver definido. `mysqlclient` está no requirements, mas settings só implementa SQLite/Postgres.
- Com `DEBUG=False`, erros 500 são gravados em `logs/django_error.log`.
- Neste checkout, `.venv` tem Python 3.12 / Django 6.1, enquanto README e `requirements.txt` falam em Python 3.13+ / Django 5.2.4. Rode pelo `.venv` e não presuma que o ambiente instalado espelha o requirements.
- `README.md` e `instruções.md` (este ignorado pelo git) são a spec original e estão parcialmente desatualizados: "Compras" não está mais no menu e `minimum_quantity` foi removido. Confie em models/views/urls/migrations.

## Estrutura

- `core/`: dashboard, classes-base de CRUD (`AppListView`, `AppCreateView`, `AppUpdateView`, `AppDeleteView`, `AppDetailView`, `AppFormPageView` em `core/views.py`), `StyledForm`/`StyledModelForm` e template tags.
- `organization/`: filiais, setores, colaboradores, fornecedores e categorias.
- `inventory/`: catálogo/estoque, inventário por colaborador e `StockMovement` (histórico).
- `supportdesk/`: ordens de serviço internas e manutenções terceirizadas (`service_type`), com equipamento, fornecedor, valor e garantia; itens/peças e baixa de estoque.
- `kanban/`: quadro com drag-and-drop; `MoveKanbanTaskView` é o endpoint JSON.
- `procurement/`: legado; rotas `/compras/` ativas, mas fora do menu. `core/tests.py` garante que "Compras" não volte à navegação.
- `accounts/`: login/logout/registro atômico de `User` + `Employee`; sem models próprios.
- `templates/shared/object_*.html`: CRUD genérico. `templates/base.html` monta a sidebar a partir de `core/context_processors.py`; adicionar rota não adiciona menu — edite o context processor (e o teste, se necessário).

## Padrões e armadilhas

- Models herdam `core.models.TimeStampedModel`; use `verbose_name` em pt-BR e `on_delete=PROTECT` para cadastros-mestre.
- Toda mudança de saldo em código novo deve usar `StockMovement.register(...)` (atômico, `select_for_update`, valida saldo). Não altere `quantity` na mão.
- `InventoryItem.assigned_employee is None` = estoque geral; não nulo = inventário em uso. As telas `item-list` e `inventory-list` são separadas por essa regra.
- `InventoryItem` não tem `department` nem `minimum_quantity` (removido na migração 0005). Não há campo de setor no item; quando alocado, o setor vem de `assigned_employee.department`.
- `Employee.save()` gera `code`; `Employee.clean()` exige filial habilitada em `department.branches`, normaliza e-mail vazio para `None` e bloqueia nome duplicado no mesmo setor/filial.
- `ServiceOrder.save()` chama `full_clean()` e preenche setor/filial a partir de `attended_user` (interno) ou do `equipment` (terceirizado); peças `PART` são baixadas por `process_service_item_usages` (idempotente via `stock_processed`).
- `ServiceOrder` interno exige `attended_user` + `technician`; terceirizado exige `equipment` + `supplier` + `service_value` + `department` + `branch`. `service_value=0.00` é válido.
- Serviço `third_party` não usa o formset `ServiceOrderItemUsage`: a seção “Itens relacionados” fica oculta e a view ignora o formset; interno continua usando.
- Selects com muitos registros usam Tom Select 2.7.0 via CDN e a classe `searchable-select`; o `<select>` nativo permanece e funciona sem JavaScript.
- `inventory:item-metadata` (`/estoque/<pk>/metadata/`) devolve filial/setor do equipamento para autopreencher o formulário de serviço.
- Compra `Entregue` integra o estoque via `sync_purchase_order_to_inventory` (idempotente via `inventory_processed`).
- Views usam `LoginRequiredMixin`; formulários de modelo devem herdar `StyledModelForm` para o estilo Tailwind.
- Dinheiro é `DecimalField`; em template use `{{ valor|currency }}` de `core_extras` (`custom_filters.py` é um placeholder morto).

## Testes

`django.test.TestCase`, sem pytest/fixtures/factories; os testes montam `Branch`, `Department`, `Employee` etc. manualmente. Rode a suíte inteira após mudanças. `core/tests.py` também cobre menu e métricas do dashboard.
