# Portal TOTALE

Painel interno para acompanhamento de produção técnica, consultivo, pontos,
metas e indicadores operacionais.

## Estrutura

- `streamlit_app.py`: autenticação e entrada do portal.
- `pages/home.py`: Visão Geral unificada (página inicial após o login).
- `pages/folgas.py`: consulta pessoal da escala de folgas e visão da equipe para perfis administrativos.
- `pages/`: visões de Início, Folgas, Produção, Consultivo, Indicadores, Admin e Acessos.
- `components/`: design system e componentes visuais reutilizáveis.
- `utils/`: autenticação, banco, prévias da Visão Geral, configurações e leitura centralizada das bases.
- `utils/_datasources.py`: loader único das bases de produção (abas `Prod` + `Gpon`), com validação de HTML, fallbacks de XLSX/CSV/Drive e acesso autenticado por service account.
- `data/`: arquivos locais de apoio.

## Execução local

> Requer **Python 3.12 ou superior** (as versões fixadas de `numpy` e
> `contourpy` usam esse requisito).

1. Crie ou ative o ambiente virtual.

2. Instale as dependências:

   ```powershell
   pip install -r requirements.txt
   ```

3. Inicie o portal:

   ```powershell
   streamlit run streamlit_app.py
   ```

## Configuração

As credenciais do Google devem ser fornecidas pelo mecanismo de Secrets do
Streamlit, usando a chave `gcp_service_account`. Os IDs das planilhas ficam
centralizados em `utils/_config.py`. Para trocar a competência sem editar
código, use os Secrets `producao_spreadsheet_id` e
`producao_mes_anterior_spreadsheet_id`. A aba **Últimos 3 meses** da página
Produtividade usa ainda `producao_dois_meses_atras_spreadsheet_id` para a
competência de dois meses atrás (por padrão, outubro/2026; a anterior é
novembro/2026). Atualize esses
Secret junto com o arquivo de mês anterior a cada nova competência; o painel
filtra os dados do técnico logado antes de agregar os resultados.

## Painel de Indicadores

`pages/indicadores.py` cruza seis abas operacionais com a Lista de Ativos e
mostra **apenas os registros do técnico logado**: visão consolidada dos seis
indicadores e um painel por indicador com o recorte de período e a evolução
diária. O login da sessão é aplicado como filtro antes do merge, então a
página não expõe dados de outros profissionais.

A planilha de indicadores precisa conter as abas `Geoloc_Os`,
`Aderencia_Ura`, `Nr35`, `Tec1` e `Baixa_Pda` (o indicador O.S. Digital é
calculado sobre a base de `Geoloc_Os`). Configure o ID dela nos Secrets do
Streamlit:

```toml
indicadores_spreadsheet_id = "SEU_ID_AQUI"
```

Alternativamente, preencha `INDICADORES_SPREADSHEET_ID` em
`utils/_config.py`. A planilha pode ser lida por exportação pública ou, se
estiver restrita, pela service account configurada em `gcp_service_account`.

## Nova Escala 5x2

A página `pages/folgas.py` aparece no menu como **Nova Escala 5x2** e lê a
primeira aba da planilha **Escala ABCDM** (`FOLGAS_SPREADSHEET_ID` em
`utils/_config.py`, substituível pelo Secret `folgas_spreadsheet_id`). Cada
técnico autenticado consulta somente sua escala, localizada pelo login; perfis
administrativos têm quatro painéis: cobertura diária com limite ajustável,
calendário operacional com detalhes por dia, conformidade 5x2 e distribuição
individual de folgas. A cobertura considera `T + FT + PD + PF` sobre os códigos
válidos `T/FT/F/FC/FF/PD/PF`; afastamentos e registros sem código ficam fora do
denominador. As horas previstas são uma estimativa de 8h24 por dia `T/FT/PD/PF`.
A fonte é atualizada em cache a cada 10 minutos e pode ser exportada
publicamente ou compartilhada com a service account `gcp_service_account`.

A página inicial do técnico também mostra, somente no dia anterior a um
descanso (`F`, `FC` ou `FF`), um alerta destacado filtrado pelo login
autenticado. **Nova Escala 5x2** também está entre os atalhos disponíveis e é
selecionado por padrão para novas sessões.

A legenda exibida é a da planilha: `T` trabalho, `F` folga, `FC` folga
compensatória, `FF` feriado/descanso, `FT` folga trabalhada, `PD` plantão de
domingo e `PF` plantão de feriado. `SUSP.` indica suspensão, `LIC PAT.` indica
licença paternidade, `ATEST.` indica atestado e `FALTA` indica falta; todos são
tratados como afastamentos. `FT` conta como trabalho, não como folga. Em caso de
falha de acesso, confira a permissão de leitura da planilha.

## Blocos HTML

Blocos HTML multilinha enviados ao Streamlit devem ser dedentados antes da
renderização (`textwrap.dedent(...).strip()`). Sem isso, a indentação do
código-fonte é interpretada como bloco de código e a página mostra as tags
`<div>` cruas em vez do componente.

## Sidebar

Todas as páginas autenticadas usam o mesmo card de perfil/logout
(`render_sidebar_portal`) e o mesmo menu lateral (`injetar_css_menu_nomes`),
com os itens Início, Produtividade, Consultivo, Indicadores, Admin e Acessos.
Os itens Admin e Acessos só aparecem para perfis administrativos; esses perfis
mantêm o sidebar escuro em todas as páginas, enquanto os demais usam o tema claro.

## Visão Geral

Após o login, o portal abre `pages/home.py`. A página reúne prévia de pontos,
O.S., consultivos/vendas e indicadores na meta, além dos quatro indicadores de
produção e de atalhos para as páginas de detalhe. Os números vêm de
`utils/_home_data.py`, com cache; se alguma fonte estiver indisponível, a página
mostra um aviso em vez de falhar. A base de produção é lida pelo mesmo parser de
`pages/producao.py`, então os dois painéis não divergem por diferença de abas ou
fallback de download. O cálculo oficial continua nas páginas específicas. A
Visão Geral mostra também a **pontuação dos últimos 3 meses** (competências mais
recentes presentes nas bases atual, anterior e histórica; `resumo_ultimos_3_meses`
em `utils/_home_data.py`), com os meses sem registros zerados.

## Produtividade e Painel de Metas

`pages/producao.py` mantém o filtro de período visível acima das abas de Resumo,
Metas, Evolução, Histórico, Mix de Serviços e Últimos 3 meses. O seletor comum de
`components/filtros.py` persiste o recorte nos parâmetros `producao_de`,
`producao_ate` e `producao_atalho`, permitindo compartilhar a URL. O Resumo usa o
mesmo recorte no técnico e na operação; o mês anterior equivalente mostra suas
datas e não apresenta percentual quando a cobertura é parcial. As janelas dos
cenários são limitadas ao filtro. A comparação semanal de 14 dias e o histórico de
três competências têm recortes próprios e legendas explícitas: esse histórico usa
competências cheias, com o mês corrente acumulado até a data disponível; a janela
de três meses usa as três competências mais recentes presentes nas bases
carregadas — e não o calendário — para não descartar a base histórica quando a
competência atual está defasada. A aba de metas mostra três cenários de fechamento
(conservador, provável e otimista), os pontos/dia necessários, uma
classificação simplificada de chance (alta/média/baixa) e os dias úteis
restantes. Os botões abaixo da tabela abrem as O.S. que compõem o acumulado de
cada meta, com opção de exportar em CSV. A aba **Últimos 3 meses** compara a
produção individual das competências atual, anterior e dois meses atrás; os
IDs históricos são configuráveis por Secrets conforme as competências avançam.

## Autenticação

`AuthManager.validar_senha()` confirma login e senha **sem abrir sessão** e é
usada na troca de senha. Somente `AuthManager.login()` autentica o usuário. A
base de autenticação é lida e gravada na aba `LOGINS` da planilha de usuários.
O acesso aceita **User** ou **Login RE**; o **Login TOA** é mantido separadamente
para vincular o técnico às bases operacionais. A lista completa de colaboradores
não é exibida nas telas públicas. A tela de login permite busca por nome (até
cinco buscas por sessão), retornando somente Login RE e User quando há uma única
correspondência; a gestão/listagem integral segue restrita à aba `🔐 Logins` do
painel Admin. Logins criados ou com
senha redefinida pelo Admin são marcados para troca obrigatória no primeiro
acesso: o usuário só entra no portal após validar a senha inicial e salvar uma
nova senha. O marcador fica junto ao hash na coluna `Pass` e é removido após a
troca bem-sucedida.

A autenticação comum aceita somente hashes Bcrypt estruturalmente válidos. Senhas
em texto puro são reconhecidas apenas no caminho explícito de migração: ao
confirmar a senha legada, o sistema grava imediatamente um Bcrypt com
`FIRST_LOGIN_PREFIX` e exige a troca antes de liberar o portal. A validação comum
de `validar_senha()` não migra por padrão; o fluxo de troca usa
`migrar_legado=True`. Tentativas incorretas não migram a conta nem geram log de
acesso, e hashes Bcrypt malformados não são tratados como texto puro.

## Histórico de acessos

Todo login válido que libera o portal adiciona uma linha à aba `ACESSOS` da
mesma planilha de usuários. A aba é criada automaticamente no primeiro login e
armazena data/hora em UTC, técnico, Login RE, User, Login TOA, perfil e evento.
Senhas e tentativas incorretas não são registradas. Validar uma senha temporária
para trocá-la também não conta como acesso; o registro ocorre no login seguinte,
quando o portal é efetivamente liberado. Se o Google Sheets estiver
indisponível, o erro fica no log do servidor e não bloqueia um login válido.

Administradores encontram a página **📋 Acessos** no menu. Ela funciona
independentemente das bases de produção e apresenta:

- quantidade de cadastros que já acessaram e que nunca acessaram;
- total de logins, primeiro e último acesso por usuário;
- histórico completo, com busca e exportação dos dados filtrados em CSV;
- horários exibidos no fuso de Brasília (BRT), embora persistidos em UTC.

O resumo por usuário considera os cadastros atuais e os associa ao histórico
por Login RE ou User. O histórico completo preserva também registros de contas
que eventualmente sejam excluídas. A service account precisa ter permissão de
edição na planilha de usuários para criar a aba e acrescentar os registros.

## Dashboards Administrativos

O Admin dispõe das abas **Últimos 3 meses** e **Insights Admin**. O histórico
compara pontos, registros, técnicos e equipes por competência e permite detalhar
uma competência por equipe e técnico. Os sinais de tendência comparam o mês
atual até a data de hoje ao mesmo número de dias do mês anterior para evitar
comparar um mês parcial com um mês fechado. Sugestões futuras de painéis (SLA,
qualidade por equipe, demanda x capacidade e exceções de dados) estão descritas
na aba Insights, com suas dependências de dados.

As bases históricas do Admin usam `producao_mes_anterior_spreadsheet_id` e
`producao_dois_meses_atras_spreadsheet_id` nos Secrets. Atualize esses IDs a cada
nova competência para manter a janela de três meses alinhada.

O filtro global do Admin usa `admin_de`, `admin_ate`, `admin_atalho` e
`admin_projeto` na URL. Carga e pré-processamento são isolados por fonte em
`utils/_admin_processing.py`: se Produção falhar, Consultivos, histórico disponível
e Logins continuam renderizando, e os blocos dependentes mostram indisponibilidade.
Um comparativo MTD não interpreta a ausência da fonte atual como zero de produção.

## Testes

Execute `.venv/bin/python -m pytest -q`. A suite inclui testes puros de períodos,
senhas e cálculos, testes de componentes e smoke tests das páginas com o runtime
Streamlit. Os smoke tests usam dados fictícios em memória e não leem nem gravam o
Google Sheets; a migração real e a navegação em navegador devem ser validadas
separadamente em um ambiente de homologação.
