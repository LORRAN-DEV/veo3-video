# Veo3 Batch Pipeline

Pipeline de geração de vídeos em lote usando o modelo **Google Veo3** via Google AI Studio (Gemini API). Lê uma lista de prompts de um arquivo CSV, chama a API para cada um, salva os vídeos gerados e registra o resultado em um log JSON.

---

## Requisitos

- Python 3.11+
- Conta no [Google AI Studio](https://aistudio.google.com) com acesso ao Veo3
- API key do Google AI Studio

---

## Instalação

```bash
# 1. Entre na pasta do projeto
cd veo3-pipeline

# 2. (Opcional) Crie um ambiente virtual
python -m venv .venv
source .venv/bin/activate   # Linux/macOS
.venv\Scripts\activate      # Windows

# 3. Instale as dependências
pip install -r requirements.txt
```

---

## Configuração

Copie o arquivo de exemplo e adicione sua chave:

```bash
cp .env.example .env
```

Edite `.env`:

```env
GOOGLE_API_KEY=sua_chave_aqui
```

Obtenha a chave em: https://aistudio.google.com/app/apikey

---

## Como usar

### Execução básica

```bash
python veo3_pipeline.py
```

Usa o arquivo `prompts.csv` da pasta atual por padrão.

### CSV personalizado

```bash
python veo3_pipeline.py --input meus_prompts.csv
```

### Dry-run (sem chamar a API)

Útil para validar o CSV antes de consumir cota:

```bash
python veo3_pipeline.py --dry-run
```

---

## Formato do CSV de entrada

O arquivo CSV deve ter obrigatoriamente as quatro colunas abaixo:

| Coluna         | Tipo    | Descrição                                      |
|----------------|---------|------------------------------------------------|
| `id`           | inteiro | Identificador único do vídeo                   |
| `prompt`       | texto   | Descrição do vídeo a ser gerado                |
| `duration`     | inteiro | Duração em segundos — aceita `5` ou `8`        |
| `aspect_ratio` | texto   | Proporção — aceita `16:9`, `9:16` ou `1:1`     |

**Exemplo (`prompts.csv`):**

```csv
id,prompt,duration,aspect_ratio
1,"A golden retriever puppy playing in autumn leaves, cinematic slow motion",8,16:9
2,"Timelapse of a city skyline transitioning from sunset to night",8,16:9
3,"Close-up of ocean waves crashing on rocks, dramatic lighting",5,9:16
```

> Valores inválidos de `duration` ou `aspect_ratio` são corrigidos automaticamente para `8` e `16:9` respectivamente, com aviso no terminal.

---

## Estrutura do projeto

```
veo3-pipeline/
├── veo3_pipeline.py   # Script principal
├── prompts.csv        # Exemplo de entrada
├── requirements.txt   # Dependências Python
├── .env.example       # Modelo do arquivo de configuração
├── .env               # Sua API key (não versionar)
├── output/            # Vídeos gerados (criado automaticamente)
└── logs/              # Logs JSON por execução (criado automaticamente)
```

---

## Como o pipeline funciona

```
prompts.csv
    │
    ▼
load_prompts()          — Lê e valida o CSV
    │
    ▼
Para cada prompt:
    │
    ├── generate_video()    — Chama a API do Veo3
    │       │
    │       ├── Inicia a operação de geração (longa duração)
    │       ├── Polling a cada 10s até concluir
    │       └── Retry automático (até 3x) em caso de falha
    │
    ├── save_video()        — Salva o .mp4 em output/
    │
    └── Registra resultado (sucesso/erro/tempo)
            │
            ▼
        save_log()          — Grava log JSON em logs/
            │
            ▼
        print_summary()     — Exibe tabela de resumo no terminal
```

### Detalhes de cada etapa

**`load_prompts()`**
Lê o CSV, verifica se as colunas obrigatórias existem e ignora linhas com prompt vazio.

**`generate_video()`**
Chama `client.models.generate_video()` com o modelo `veo-3.0-generate-preview`. Como a geração é assíncrona (pode levar minutos), faz polling a cada 10 segundos até a operação ser concluída. Em caso de erro de rede ou da API, tenta novamente até 3 vezes com espera crescente entre as tentativas (backoff exponencial: 10s → 20s → 40s, máximo 60s).

**`save_video()`**
Baixa os bytes do vídeo via `client.files.download()` e grava em `output/video_{id}_{timestamp}.mp4`.

**`save_log()`**
Ao final do batch, grava um arquivo `logs/batch_{timestamp}.json` com o resultado de cada vídeo:

```json
[
  {
    "id": "1",
    "prompt": "A golden retriever puppy...",
    "success": true,
    "output_file": "output/video_1_20250228_143022.mp4",
    "elapsed_s": 95.3,
    "error": null
  }
]
```

**`print_summary()`**
Exibe no terminal uma tabela com ID, arquivo gerado, status (OK / ERRO), tempo e mensagem de erro, seguida de um contador geral de sucesso e falhas.

---

## Saída no terminal

```
─────────────────── Veo3 Batch Pipeline ───────────────────
Prompts carregados: 3

⠸ Gerando ID 1 ████████░░░░  1/3  [00:01:35]

→ ID 1: A golden retriever puppy playing in autumn leaves...
  Aguardando geração......... concluído!
  Salvo em: output/video_1_20250228_143022.mp4

→ ID 2: Timelapse of a city skyline...
  ...

Log salvo em: logs/batch_20250228_143022.json

┌─────────────────────────────────────────────────────┐
│               Resumo do Batch                       │
├──────┬────────────────────────────┬────────┬───────┤
│  ID  │ Arquivo                    │ Status │ Tempo │
├──────┼────────────────────────────┼────────┼───────┤
│  1   │ output/video_1_...mp4      │   OK   │  95s  │
│  2   │ output/video_2_...mp4      │   OK   │ 102s  │
│  3   │ -                          │  ERRO  │  12s  │
└──────┴────────────────────────────┴────────┴───────┘

Total: 3 | Sucesso: 2 | Falhas: 1
```

---

## Dependências

| Pacote          | Finalidade                                         |
|-----------------|----------------------------------------------------|
| `google-genai`  | SDK oficial do Google para Gemini / Veo3           |
| `python-dotenv` | Carrega variáveis de ambiente do arquivo `.env`    |
| `rich`          | Progress bar e tabelas coloridas no terminal       |
| `tenacity`      | Retry automático com backoff exponencial           |

---

## Limitações conhecidas

- Durações aceitas pela API: **5s** ou **8s** apenas.
- Aspect ratios aceitos: **16:9**, **9:16**, **1:1**.
- A geração de cada vídeo pode levar entre **1 e 3 minutos**.
- O pipeline processa os vídeos **sequencialmente** (um por vez).
- Disponibilidade do Veo3 depende da sua região e plano do Google AI Studio.
