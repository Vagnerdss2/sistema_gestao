# Manutenção de equipamentos por terceiros + busca de pessoas

Data: 2026-12-08
Status: aguardando aprovação

## Intenção

Reaproveitar a área de Serviços (`supportdesk.ServiceOrder`) para registrar também manutenções feitas por terceiros, sem criar outro módulo. O formulário deve pedir equipamento, data, valor, serviço efetuado, garantia e setor do equipamento. Os campos de pessoa (usuário atendido, técnico, responsável etc.) devem ter busca por nome.

## Abordagem

Extensão do `ServiceOrder` existente, com `service_type` (Interno/Terceirizado) e validação condicional. Um model/app separado foi descartado porque duplicaria lista, detalhe, dashboard e vínculo com Kanban, e o usuário já indicou reaproveitar a área de Serviços.

Para a busca, usar Tom Select via CDN (vanilla JS) nos `<select>` de pessoa. Alternativas descartadas: input que apenas filtra opções (menos fluido e mais código) e Select2 (exige jQuery). O Tom Select mantém o `<select>` do Django por baixo, então a validação e o autopreenchimento atuais continuam funcionando.

## Modelo (`supportdesk.ServiceOrder`)

Novos campos:

- `service_type`: choices `internal` (Interno, padrão) / `third_party` (Terceirizado).
- `equipment`: FK `inventory.InventoryItem`, opcional, `SET_NULL`, related_name `service_orders`.
- `supplier`: FK `organization.Supplier`, opcional, `SET_NULL`, related_name `service_orders`.
- `service_value`: `Decimal(max_digits=12, decimal_places=2)`, opcional.
- `has_warranty`: booleano, padrão `False`.

Alterações:

- `attended_user` e `technician` passam a aceitar nulo/vazio.
- `clean()`:
  - Interno: exige `attended_user` e `technician`; mantém a validação de setor/filial do colaborador atendido.
  - Terceirizado: exige `equipment`, `supplier`, `service_value`, `department` e `branch`.
  - Com equipamento: preenche `branch` com `equipment.branch`; se houver `assigned_employee`, preenche `department` com o setor desse colaborador. O usuário ainda pode ajustar setor/filial, respeitando `department.branches`.
- `save()`: mantém o autopreenchimento atual para interno e ganha o autopreenchimento por equipamento; continua chamando `full_clean()`.
- Reaproveitar `service_datetime` para a data e `solution_description` para o serviço efetuado (rótulo ajustado no formulário).

## Formulário e telas

- `ServiceOrderForm` ganha os novos campos, com `searchable-select` em `equipment`, `supplier`, `attended_user`, `technician` e nos demais selects de pessoa.
- Validação condicional no formulário para mensagens de erro por campo.
- `service_form.html`: mostra/oculta os blocos de interno vs. terceirizado conforme `service_type`; mantém o autopreenchimento de setor/filial ao trocar usuário/equipamento.
- Novo endpoint JSON `inventory:item-metadata` (`/estoque/<pk>/metadata/`) retorna filial e setor do colaborador vinculado ao equipamento, para o formulário preencher setor/filial ao escolher o equipamento.
- `service_detail.html`: exibe tipo, equipamento, terceiro, valor e garantia; usa “—” para usuário/técnico ausentes.
- `service_list.html` (novo): tabela com tipo, equipamento/terceiro, setor/filial, data, valor, garantia e status; filtros por texto, tipo e status.
- Dashboard: últimos serviços mostram equipamento/terceiro quando não houver usuário/técnico.
- Admin: novos campos em `list_display`, `list_filter` e `search_fields`.

## Busca de pessoas (Tom Select)

- Incluir CSS/JS do Tom Select no `base.html` e inicializar todo `select.searchable-select`.
- Aplicar a classe em:
  - `ServiceOrderForm`: `attended_user`, `technician`, `supplier`, `equipment`.
  - `KanbanTaskForm`: `assignee`.
  - `AssignEmployeeForm`: `employee`.
  - `InventoryItemForm`: `assigned_employee`.
  - `ServiceOrderItemUsageForm`: `item`.
- O `<select>` original permanece; sem JavaScript ou se o CDN falhar, o formulário continua funcionando.
- O autopreenchimento de setor/filial existente continua disparando no `change`.

## Fora de escopo

- Criar um app/model separado de manutenção.
- Cadastro de fornecedor dentro do formulário de serviço (usar a tela de Fornecedores).
- Busca remota/paginada de colaboradores; a lista atual é pequena e a busca do Tom Select é local.
- Relatórios/exportação específicos de manutenção.

## Verificação

- Migração nova para `supportdesk`, aplicada localmente.
- Testes existentes continuam passando.
- Novos testes: interno ainda exige usuário/técnico; terceirizado aceita sem eles, mas exige equipamento/fornecedor/valor/setor/filial; autopreenchimento por equipamento; formulário renderiza a classe de busca.
- `.venv/bin/python manage.py check`, `makemigrations --check --dry-run` e suíte completa.
