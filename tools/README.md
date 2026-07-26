# tools

Utilitários auxiliares do repositório, executados fora do fluxo principal de análise
de dados (`src/main.py`).

## bing_imagem_diaria.py

Automatiza, na página inicial do Bing, o fluxo de captura da imagem do dia:

1. Abre `https://www.bing.com/` com locale `pt-BR`;
2. Identifica e clica no objeto da imagem do dia — por padrão
   *"O templo construído pelo mar"*. Como a descrição muda diariamente, a
   identificação usa semelhança de texto (não um seletor fixo);
3. Após a alteração da página, seleciona e copia o texto da descrição e dos
   direitos autorais para a área de transferência e para
   `<saida>/descricao_e_direitos.txt`;
4. Clica no botão de download (ícone de seta para baixo);
5. Na página que abre com a imagem, baixa o arquivo de imagem em `<saida>/`.

### Instalação

```bash
pip install playwright
python -m playwright install chromium
```

### Uso

```bash
# Fluxo padrão
python tools/bing_imagem_diaria.py

# Informando o objeto do dia e a pasta de destino
python tools/bing_imagem_diaria.py --alvo "O templo construído pelo mar" --saida ./downloads

# Acompanhando a execução com o navegador visível
python tools/bing_imagem_diaria.py --visivel
```

### Argumentos

| Argumento | Padrão | Descrição |
|---|---|---|
| `--alvo` | `O templo construído pelo mar` | Texto do objeto a ser clicado. |
| `--saida` | `bing_download` | Pasta de destino do texto e da imagem. |
| `--minimo` | `0.6` | Semelhança mínima (0.0 a 1.0) para aceitar o objeto. |
| `--visivel` | desligado | Executa com a janela do navegador visível. |
| `--forcar` | desligado | Usa o melhor candidato mesmo abaixo da semelhança mínima. |
| `--url` | página inicial do Bing | Endereço a ser aberto. |

A variável de ambiente `BING_CHROMIUM_PATH` aponta um Chromium já instalado,
útil quando a revisão baixada pelo Playwright não está disponível.

### Quando o Bing muda a página

Se o objeto ou o botão de download não forem localizados, o script encerra com
código `1` e grava `diagnostico_*.png` e `diagnostico_*.html` na pasta de saída,
para conferência dos textos e seletores disponíveis no dia.

### Testes

As funções de normalização, comparação de texto e separação de descrição e
direitos autorais têm doctests:

```bash
python -m doctest tools/bing_imagem_diaria.py -v
```
