# Sistema de Gerenciamento de Solicitações de Impressão 3D

## 1. Sobre o projeto

O projeto consiste no desenvolvimento de uma aplicação web para gerenciamento de solicitações de impressão 3D em um ambiente universitário.

O sistema permitirá que estudantes enviem modelos tridimensionais para impressão, acompanhem o andamento de suas solicitações e realizem alterações quando permitido.

Também contará com uma área administrativa, na qual os responsáveis pelas impressões poderão consultar os pedidos, acessar os arquivos STL e controlar o andamento da fila de impressão.

O objetivo é centralizar e organizar o processo de solicitação de impressões 3D, tornando-o mais acessível para os estudantes e facilitando o gerenciamento para os administradores.

## 2. Tecnologias utilizadas

### Backend
- Python
- Django

### Frontend
- HTML5
- CSS3
- JavaScript
- Bootstrap 5

### Banco de dados
- SQLite durante o desenvolvimento inicial.
- PostgreSQL como opção para o ambiente de produção.

### Bibliotecas e ferramentas adicionais
- Three.js: possível utilização para visualização de modelos 3D diretamente no navegador.
- Trimesh: possível utilização para análise de arquivos STL e obtenção de informações geométricas.
- HTMX: possível utilização para carregamento dinâmico de conteúdo e paginação.
- Git e GitHub: controle de versão do projeto.

## 3. Funcionalidades do sistema

A aplicação será dividida em duas áreas principais:

- Área do estudante.
- Área administrativa.

### 3.1. Área do estudante

A página do estudante será responsável pelo envio de novas solicitações e pelo acompanhamento dos pedidos existentes.

#### Envio de solicitação

O formulário deverá permitir o envio das seguintes informações:

| Campo | Obrigatório |
|---|---|
| Arquivo STL | Sim |
| Quantidade de peças | Sim |
| Matrícula do estudante | Sim |
| E-mail para contato | Sim |
| Telefone para contato | Não |
| Pelo menos uma dimensão da peça | Sim |
| Disciplina relacionada | Sim |
| Descrição da peça | Sim |
| Preferência de cor | Não |
| Fotografias de referência | Não |
| Link de vídeo demonstrativo | Não |

O formulário deverá apresentar uma mensagem informando que descrições mais detalhadas aumentam as chances de uma impressão bem-sucedida.

As informações dimensionais deverão permitir a identificação da unidade de medida utilizada.

#### Listagem de solicitações

Os estudantes poderão consultar as solicitações cadastradas e acompanhar seus respectivos estados.

Cada solicitação deverá apresentar:

- Nome do arquivo STL.
- Quantidade de peças.
- Breve descrição.
- Estado atual da solicitação.

Os estados serão identificados visualmente pelas seguintes cores:

| Estado | Cor | Significado |
|---|---|---|
| Aguardando | Amarelo | Solicitação recebida, ainda não iniciada. |
| Em execução | Azul | Impressão atualmente em andamento. |
| Concluído | Verde | Impressão finalizada. |
| Problema | Vermelho | Solicitação com algum problema durante o processo. |

A cor será apenas uma representação visual do estado armazenado no banco de dados.

#### Organização das solicitações

A página contará com duas abas:

**Em execução**
- Solicitações com estado Em execução aparecerão primeiro.
- Solicitações Aguardando aparecerão em seguida.
- As solicitações Aguardando serão ordenadas pela data de envio, das mais antigas para as mais recentes.

**Executados**
- Apresentará solicitações Concluídas e com Problema.
- A ordenação será da mais recente para a mais antiga.

A posição de uma solicitação na fila de exibição não representa necessariamente sua ordem real de impressão. A definição da sequência de produção será responsabilidade dos administradores.

#### Paginação e carregamento dinâmico

A listagem deverá utilizar carregamento progressivo (infinite scroll).

- Carregar inicialmente 20 solicitações.
- Ao chegar próximo ao final da página, carregar mais 20.
- Evitar carregar todos os registros simultaneamente.

### 3.2. Edição e exclusão de solicitações

O estudante poderá editar ou excluir uma solicitação somente quando ela estiver nos estados:

- Aguardando.
- Problema.

Para realizar essas operações, deverá informar os dados de autorização correspondentes à solicitação.

Na tela principal, o botão **Editar envio** solicita somente o código de autorização recebido no cadastro. O código localiza exclusivamente a solicitação. Após validar o código, a edição fica autorizada naquela sessão por 15 minutos. A validação de códigos é limitada a 10 tentativas por endereço IP a cada 15 minutos.

O botão **Verificar status do pedido** consulta o estado atual usando somente o código do pedido.

Após a edição de uma solicitação que estava no estado Problema, seu estado deverá retornar automaticamente para Aguardando.

Estudantes não poderão alterar diretamente o estado das solicitações.

### 3.3. Área administrativa

A área administrativa será destinada aos responsáveis pelo gerenciamento das impressões.

O acesso deverá ser protegido por autenticação, utilizando usuário e senha.

Os administradores terão acesso às seguintes funcionalidades:

- Visualizar todas as solicitações.
- Consultar todas as informações de cada solicitação.
- Acessar e baixar os arquivos STL.
- Visualizar fotografias e demais anexos.
- Alterar o estado das solicitações.
- Consultar o histórico de alterações.
- Registrar observações sobre problemas encontrados.

Os administradores poderão definir qualquer um dos quatro estados:

- Aguardando.
- Em execução.
- Concluído.
- Problema.

Quando uma solicitação for marcada como Problema, deverá ser possível registrar uma justificativa para informar o estudante sobre o ocorrido.

A tela de gestão também oferece estatísticas mensais: pedidos e estados atuais agrupados pelo mês de envio, e tempo em execução dividido por mês. O gráfico mostra os pedidos atualmente concluídos; ao focar ou passar o cursor em uma barra, são exibidos os pedidos, estados atuais, tempo em execução, potência média aproximada de 175 W e consumo estimado na faixa de 100–250 W. A taxa de sucesso considera pedidos atualmente concluídos ÷ pedidos enviados no mês.

### Limite de armazenamento e retenção de arquivos

- O sistema conta os arquivos dentro da pasta implantada do projeto, incluindo banco SQLite, código, dependências e mídia, mas excluindo `.git`. O uso do sistema operacional e de caminhos externos à pasta do projeto depende da cota configurada na hospedagem.
- 480 MiB agenda a limpeza para a próxima meia-noite no fuso `America/Sao_Paulo`; a limpeza mensal ocorre no último sábado do mês. Sem cron, a rotina é executada na primeira requisição recebida após o horário previsto.
- A limpeza mensal apaga apenas STL e fotos de pedidos concluídos enviados há mais de seis meses. Pedidos, anexos como registros e histórico permanecem no SQLite. Se a pasta atingir 512 MiB, o sistema tenta liberar arquivos concluídos imediatamente.
- Novos uploads são admitidos somente se couberem dentro do limite operacional de 500 MiB, reservando margem até o teto rígido de 512 MiB. Se não houver espaço recuperável, o envio é recusado com instrução para contatar a sala de impressão 3D; as páginas e os dados existentes continuam disponíveis.
- Cada pedido aceita até duas fotos de referência.
- O SQLite reutiliza páginas liberadas internamente; remover arquivos de mídia não apaga registros nem exige `VACUUM`. O tamanho da pasta do projeto não inclui áreas temporárias ou arquivos externos administrados pela plataforma de hospedagem.

## 4. Autenticação e segurança

A aplicação deverá implementar mecanismos de segurança para proteger as informações dos estudantes e impedir alterações não autorizadas.

### Autenticação administrativa

O acesso à área administrativa será restrito a usuários autenticados.

O Django deverá ser utilizado para gerenciar usuários, senhas e permissões.

### Autorização dos estudantes

Não será obrigatório criar uma conta individual para cada estudante.

A proposta inicial é utilizar um sistema de identificação por solicitação:

1. Cada solicitação receberá um protocolo único.
2. Será gerado um código individual de autorização.
3. O estudante utilizará somente o código para acessar as opções de edição e exclusão.
4. O código deverá ser armazenado no banco de dados utilizando hash, nunca em texto puro.

O sistema deverá limitar tentativas de validação e impedir alterações sem autorização.

Caso o estudante perca seu código, deverá existir um procedimento de recuperação com auxílio administrativo.

### Proteção dos arquivos

Os arquivos STL e demais anexos não deverão ficar disponíveis publicamente.

O acesso deverá ser realizado por meio de mecanismos de autorização no backend.

Também deverão ser implementadas validações de:
- Tipo real do arquivo enviado.
- Tamanho máximo dos arquivos.
- Extensões permitidas.
- Permissões de acesso aos arquivos.

### Proteção de dados

A aplicação deverá considerar os princípios da Lei Geral de Proteção de Dados (LGPD), evitando a exposição desnecessária de informações pessoais.

A listagem pública não deverá apresentar matrícula, e-mail, telefone ou outros dados pessoais dos estudantes.

## 5. Notificações por e-mail

A aplicação deverá contar futuramente com um sistema de notificações automáticas.

Após o envio de uma solicitação, o estudante deverá receber um e-mail contendo:

- Confirmação de recebimento.
- Número de protocolo.
- Código de autorização.
- Nome do arquivo enviado.
- Quantidade solicitada.
- Informações sobre o acompanhamento do pedido.

Também poderão ser enviadas notificações quando ocorrerem alterações importantes:

- Solicitação recebida.
- Impressão iniciada.
- Impressão concluída.
- Problema identificado.

O envio de e-mails não deverá impedir o cadastramento de uma solicitação caso ocorra alguma falha no serviço de e-mail. O sistema deverá permitir o registro e a tentativa posterior de envio.

## 6. Estrutura inicial do banco de dados

O banco de dados deverá ser organizado de maneira relacional, evitando concentrar todas as informações em uma única tabela.

As principais entidades previstas são:

### Pedidos

Responsável pelo armazenamento das informações principais das solicitações.

Campos previstos:

- ID.
- Protocolo único.
- Matrícula.
- E-mail.
- Telefone.
- Arquivo STL.
- Nome original do arquivo.
- Quantidade.
- Dimensões X, Y e Z.
- Unidade de medida.
- Disciplina.
- Descrição.
- Cor desejada.
- Link de vídeo.
- Estado da solicitação.
- Hash do código de autorização.
- Data de envio.
- Data de atualização.

### Anexos

Responsável pelo armazenamento de fotografias e outros arquivos complementares.

Campos previstos:

- ID.
- Pedido relacionado.
- Arquivo.
- Tipo de anexo.
- Data de envio.

### Histórico de pedidos

Responsável por registrar as alterações realizadas nas solicitações.

Campos previstos:

- ID.
- Pedido relacionado.
- Estado anterior.
- Novo estado.
- Observação.
- Administrador responsável, quando aplicável.
- Data da alteração.

### Usuários administrativos

Será utilizada a estrutura de autenticação nativa do Django para gerenciar os administradores, evitando a criação desnecessária de um sistema próprio de senhas.

## 7. Organização inicial do projeto Django

A estrutura deverá ser organizada em aplicativos independentes, facilitando a manutenção e a expansão do sistema.

Estrutura sugerida:

```text
ProgII/
├── manage.py
├── config/                         # configuração do projeto (já existe)
├── pedidos/                        # pedido, fila pública e edição por código
│   ├── migrations/
│   ├── templates/pedidos/
│   │   ├── pagina_aluno.html       # aviso, formulário e as duas abas
│   │   ├── sucesso.html            # exibe o código e o aviso para guardá-lo
│   │   ├── editar.html
│   │   └── partials/
│   │       └── item_fila.html
│   ├── models.py                   # Pedido e PedidoFoto
│   ├── forms.py
│   ├── services.py                 # código, ordenação das abas, volta ao amarelo
│   ├── views.py
│   └── urls.py
├── gestao/                         # mesma fila, com dados completos
│   ├── templates/gestao/
│   │   ├── login.html
│   │   ├── fila.html
│   │   └── detalhe.html
│   ├── views.py                    # consulta, status e download do STL
│   └── urls.py
├── templates/
│   └── base.html                   # layout único, responsivo
└── static/
|   └── css/base.css
│
├── manage.py
├── requirements.txt
├── .gitignore
└── README.md
```

Responsabilidades:

*pedidos* guarda a solicitação e atende a página do aluno. O envio não exige conta: o aluno preenche o formulário, recebe um código e, para alterar ou apagar, informa matrícula e código. A matrícula não aparece na fila pública.
*gestao* é a mesma fila para quem administra o campus. Exige login de um usuário marcado como equipe, porque essa tela mostra a matrícula, todos os campos, o arquivo STL e permite mudar o status. O aluno continua sem login.
*templates/* e *static/* continuam com o layout compartilhado entre computador e celular.

A estrutura poderá ser ajustada conforme o desenvolvimento evoluir.

## 8. Interface e experiência do usuário

A aplicação deverá possuir uma interface simples, intuitiva e responsiva.

Os principais requisitos visuais são:

- Compatibilidade com computadores, tablets e celulares.
- Navegação simples e objetiva.
- Formulários organizados e de fácil preenchimento.
- Identificação visual clara dos estados das solicitações.
- Listagens organizadas e com boa legibilidade.
- Feedback visual após operações de cadastro, edição e exclusão.
- Mensagens claras em caso de erros ou problemas.

A interface deverá priorizar a facilidade de utilização, considerando que poderá ser acessada por estudantes com diferentes níveis de familiaridade com tecnologia.

## 9. Funcionalidades futuras

Além das funcionalidades principais, algumas melhorias poderão ser implementadas posteriormente:

- Visualização tridimensional dos arquivos STL diretamente no navegador.
- Análise automática das dimensões dos modelos enviados.
- Relatórios de quantidade de impressões realizadas.
- Estatísticas de solicitações por disciplina.
- Histórico completo das solicitações de cada estudante.
- Notificações automáticas por e-mail.
- Filtros e mecanismos de pesquisa na área administrativa.
- Controle de prioridade das solicitações.

Essas funcionalidades não são requisitos obrigatórios para a primeira versão.

## 10. Etapas de desenvolvimento

O desenvolvimento será dividido em etapas para facilitar a implementação e os testes.

| Etapa | Funcionalidade |
|---|---|
| 1 | Configuração inicial do Django e banco de dados. |
| 2 | Criação dos modelos e cadastro de solicitações. |
| 3 | Upload e armazenamento dos arquivos STL e anexos. |
| 4 | Listagem de solicitações e identificação dos estados. |
| 5 | Implementação das abas e paginação dinâmica. |
| 6 | Desenvolvimento da área administrativa. |
| 7 | Implementação da alteração dos estados. |
| 8 | Implementação da edição e exclusão de solicitações. |
| 9 | Implementação dos protocolos e códigos de autorização. |
| 10 | Implementação das notificações por e-mail. |
| 11 | Testes, validações e melhorias de segurança. |
| 12 | Melhorias visuais e funcionalidades adicionais. |

A ordem poderá ser ajustada conforme as dependências técnicas identificadas durante o desenvolvimento.

## 11. Orientações para desenvolvimento com IA

Ao utilizar ferramentas de inteligência artificial, como o Cursor, deverão ser respeitadas as seguintes orientações:

1. Sempre analisar a estrutura atual do projeto antes de realizar alterações.
2. Consultar este README para compreender os objetivos e requisitos da aplicação.
3. Não recriar funcionalidades que já estejam implementadas.
4. Não remover ou sobrescrever código existente sem necessidade.
5. Explicar as alterações realizadas nos arquivos.
6. Priorizar uma implementação modular e organizada.
7. Manter a compatibilidade entre os aplicativos Django.
8. Implementar validações importantes no backend, não somente no frontend.
9. Evitar adicionar dependências desnecessárias.
10. Atualizar este README quando houver mudanças importantes na arquitetura ou nos requisitos.

## 12. Estado atual do projeto

Este documento representa a especificação inicial da aplicação.

As funcionalidades descritas são requisitos planejados e não devem ser consideradas implementadas até que sejam efetivamente desenvolvidas e testadas.

O desenvolvimento inicial utiliza Python, Django e um ambiente virtual localizado na pasta `venv`.

As próximas etapas deverão priorizar a configuração do projeto, a estruturação dos aplicativos Django e a implementação do cadastro de solicitações.

---

**Projeto:** Sistema de Gerenciamento de Solicitações de Impressão 3D  
**Linguagem principal:** Python  
**Framework backend:** Django  
**Status:** Em desenvolvimento
