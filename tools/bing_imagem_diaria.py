#### bing_imagem_diaria.py
# Automação da imagem diária do Bing (https://www.bing.com/).
# Fluxo executado pelo script:
#   1. Abre https://www.bing.com/ com locale pt-BR;
#   2. Localiza e clica no objeto da imagem do dia (ex.: "O templo construído pelo mar").
#      A descrição muda diariamente, por isso a identificação é feita por semelhança
#      de texto e não por seletor fixo;
#   3. Após a alteração da página, seleciona e copia o texto da descrição e dos
#      direitos autorais (área de transferência + arquivo .txt);
#   4. Clica no botão de download (ícone de seta para baixo);
#   5. Na página que abre com a imagem, faz o download do arquivo de imagem.
#
# Requisitos:
#   $ pip install playwright
#   $ python -m playwright install chromium
#
# Exemplos de uso:
#   $ python tools/bing_imagem_diaria.py
#   $ python tools/bing_imagem_diaria.py --alvo "O templo construído pelo mar"
#   $ python tools/bing_imagem_diaria.py --saida ./downloads --visivel
#   $ python -m doctest tools/bing_imagem_diaria.py -v

import argparse
import os
import re
import sys
import unicodedata

# Palavras sem valor discriminante na comparação do texto do objeto
PALAVRAS_IGNORADAS = {
    "o", "a", "os", "as", "um", "uma", "de", "do", "da", "dos", "das",
    "no", "na", "nos", "nas", "em", "pelo", "pela", "por", "e", "com", "que",
}

# Termos que identificam o botão de download (ícone de seta para baixo)
TERMOS_DOWNLOAD = ("download", "baixar", "descarregar", "salvar imagem", "fazer download")

# Endereço da página inicial do Bing
URL_BING = "https://www.bing.com/"


def normalizar(texto):
    """
    ### Normaliza um texto para comparação: sem acentos, minúsculo e espaços colapsados
    # Retorna string vazia quando o texto é None.

    Exemplo (doctest):
    >>> normalizar('O templo construído pelo mar')
    'o templo construido pelo mar'
    >>> normalizar('  Direitos   AUTORAIS ')
    'direitos autorais'
    >>> normalizar(None)
    ''
    """
    if not texto:
        return ""
    sem_acento = unicodedata.normalize("NFKD", str(texto))
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def pontuar_correspondencia(alvo, candidato):
    """
    ### Calcula a semelhança entre o texto procurado e um texto candidato
    # Retorna a fração (0.0 a 1.0) das palavras relevantes do alvo presentes no candidato.
    # Permite identificar o objeto mesmo quando a descrição do dia muda.

    Exemplo (doctest):
    >>> pontuar_correspondencia('O templo construído pelo mar', 'O templo construído pelo mar')
    1.0
    >>> pontuar_correspondencia('O templo construído pelo mar', 'Templo de Poseidon: construido a beira do MAR')
    1.0
    >>> round(pontuar_correspondencia('O templo construído pelo mar', 'O templo antigo'), 2)
    0.33
    >>> pontuar_correspondencia('O templo construído pelo mar', 'Entrar na conta Microsoft')
    0.0
    >>> pontuar_correspondencia('', 'qualquer texto')
    0.0
    """
    palavras = [p for p in normalizar(alvo).split() if p not in PALAVRAS_IGNORADAS]
    if not palavras:
        return 0.0
    texto = normalizar(candidato)
    encontradas = sum(1 for p in palavras if p in texto)
    return encontradas / len(palavras)


def escolher_melhor(alvo, candidatos, minimo=0.6):
    """
    ### Escolhe, entre os candidatos, o elemento que melhor corresponde ao alvo
    # candidatos: lista de dicionários com as chaves 'texto', 'title' e 'aria'.
    # Retorna (candidato, pontuacao) ou (None, melhor_pontuacao) se ficar abaixo do mínimo.

    Exemplo (doctest):
    >>> cands = [
    ...   {'idx': 0, 'texto': 'Entrar', 'title': '', 'aria': ''},
    ...   {'idx': 1, 'texto': '', 'title': 'O templo construído pelo mar', 'aria': ''},
    ...   {'idx': 2, 'texto': 'Notícias do dia', 'title': '', 'aria': ''}]
    >>> melhor, pontos = escolher_melhor('O templo construído pelo mar', cands)
    >>> melhor['idx'], pontos
    (1, 1.0)
    >>> escolher_melhor('Aurora boreal na Islândia', cands)
    (None, 0.0)
    >>> escolher_melhor('qualquer coisa', [])
    (None, 0.0)
    """
    melhor, melhor_pontos = None, 0.0
    for candidato in candidatos:
        pontos = max(
            pontuar_correspondencia(alvo, candidato.get("texto")),
            pontuar_correspondencia(alvo, candidato.get("title")),
            pontuar_correspondencia(alvo, candidato.get("aria")),
        )
        if pontos > melhor_pontos:
            melhor, melhor_pontos = candidato, pontos
    if melhor_pontos < minimo:
        return None, melhor_pontos
    return melhor, melhor_pontos


def parece_botao_download(elemento):
    """
    ### Verifica se um elemento é o botão de download da imagem (seta para baixo)
    # Analisa aria-label, title, id, classe e href do elemento.

    Exemplo (doctest):
    >>> parece_botao_download({'aria': 'Baixar esta imagem', 'title': '', 'id': '', 'cls': '', 'href': ''})
    True
    >>> parece_botao_download({'aria': '', 'title': 'Download image', 'id': '', 'cls': '', 'href': ''})
    True
    >>> parece_botao_download({'aria': '', 'title': '', 'id': 'downloadLink', 'cls': '', 'href': ''})
    True
    >>> parece_botao_download({'aria': '', 'title': '', 'id': '', 'cls': 'hp_dl_btn', 'href': ''})
    True
    >>> parece_botao_download({'aria': '', 'title': '', 'id': '', 'cls': '', 'href': '/th?id=OHR.Templo_PT-BR123_UHD.jpg'})
    True
    >>> parece_botao_download({'aria': 'Entrar', 'title': '', 'id': 'id_l', 'cls': 'nav', 'href': '/rewards'})
    False
    """
    texto = normalizar(
        " ".join([elemento.get("aria") or "", elemento.get("title") or ""])
    )
    if any(termo in texto for termo in TERMOS_DOWNLOAD):
        return True
    identificacao = normalizar(
        " ".join([elemento.get("id") or "", elemento.get("cls") or ""])
    )
    if re.search(r"\b(dl|download)\b|download|_dl|dl_", identificacao):
        return True
    href = elemento.get("href") or ""
    return "id=OHR." in href or "OHR." in href


def separar_descricao_direitos(texto):
    """
    ### Separa a descrição da imagem dos direitos autorais
    # O Bing apresenta os direitos entre parênteses iniciados por ©, logo após a descrição.
    # Texto residual após os parênteses (ícones de botões vizinhos, por exemplo) é descartado.
    # Retorna a tupla (descricao, direitos); direitos vem vazio quando não há o padrão.

    Exemplo (doctest):
    >>> separar_descricao_direitos('Templo de Poseidon, Grécia (© Ivan Vdovin/Getty Images)')
    ('Templo de Poseidon, Grécia', '© Ivan Vdovin/Getty Images')
    >>> separar_descricao_direitos('Templo de Poseidon (© Getty Images) \\u2193')
    ('Templo de Poseidon', '© Getty Images')
    >>> separar_descricao_direitos('O templo construído pelo mar')
    ('O templo construído pelo mar', '')
    >>> separar_descricao_direitos('')
    ('', '')
    """
    texto = " ".join((texto or "").split())
    encontrado = re.search(r"\((©[^()]*)\)", texto)
    if not encontrado:
        return texto, ""
    descricao = texto[: encontrado.start()].strip(" \t-–—|·")
    return descricao, encontrado.group(1).strip()


def nome_arquivo_de_url(url, padrao="bing_imagem_diaria.jpg"):
    """
    ### Deriva um nome de arquivo a partir da URL da imagem do Bing
    # Usa o identificador OHR quando presente; senão o último trecho do caminho.

    Exemplo (doctest):
    >>> nome_arquivo_de_url('https://www.bing.com/th?id=OHR.SounionTemple_PT-BR123_UHD.jpg&pid=hp')
    'OHR.SounionTemple_PT-BR123_UHD.jpg'
    >>> nome_arquivo_de_url('https://www.bing.com/images/fotos/paisagem.png?w=1920')
    'paisagem.png'
    >>> nome_arquivo_de_url('https://www.bing.com/th?pid=hp')
    'bing_imagem_diaria.jpg'
    """
    encontrado = re.search(r"id=(OHR\.[^&]+)", url or "")
    if encontrado:
        return encontrado.group(1)
    caminho = (url or "").split("?")[0].rstrip("/")
    nome = caminho.split("/")[-1]
    return nome if re.search(r"\.(jpg|jpeg|png|webp|bmp)$", nome, re.I) else padrao


# Script JS que coleta os elementos visíveis da página e os numera para posterior clique
JS_COLETAR_ELEMENTOS = """
() => {
  const coletados = [];
  const seletor = 'a, button, div, span, h1, h2, h3, p, li, img, svg';
  document.querySelectorAll(seletor).forEach((el) => {
    const area = el.getBoundingClientRect();
    if (area.width < 4 || area.height < 4) return;
    const texto = (el.innerText || '').trim();
    const title = el.getAttribute('title') || '';
    const aria = el.getAttribute('aria-label') || '';
    const alt = el.getAttribute('alt') || '';
    if (!texto && !title && !aria && !alt) return;
    if (texto.length > 500) return;
    const idx = coletados.length;
    el.setAttribute('data-bing-idx', String(idx));
    coletados.push({
      idx: idx,
      tag: el.tagName.toLowerCase(),
      texto: texto,
      title: title,
      aria: aria || alt,
      href: el.getAttribute('href') || '',
      id: el.id || '',
      cls: (el.getAttribute('class') || '')
    });
  });
  return coletados;
}
"""


def coletar_elementos(page):
    """
    ### Coleta os elementos visíveis da página, marcando-os com o atributo data-bing-idx
    # Retorna a lista de dicionários usada por escolher_melhor e parece_botao_download.
    """
    return page.evaluate(JS_COLETAR_ELEMENTOS)


def copiar_para_area_de_transferencia(page, texto):
    """
    ### Copia o texto para a área de transferência do navegador
    # Retorna True em caso de sucesso; False quando o navegador nega a permissão.
    """
    try:
        page.evaluate("(t) => navigator.clipboard.writeText(t)", texto)
        return True
    except Exception as erro:
        print(f"Aviso: não foi possível copiar para a área de transferência ({erro}).")
        return False


def escolher_texto_descricao(valores):
    """
    ### Escolhe, entre textos da página, o que contém descrição e direitos autorais
    # Prefere o nó mais justo (texto mais curto) que traga descrição seguida de '(© ...)',
    # evitando contêineres que agregam o texto de botões vizinhos.
    # Retorna string vazia quando nenhum texto tem o símbolo ©.

    Exemplo (doctest):
    >>> escolher_texto_descricao([
    ...   'Templo, Grécia (© Getty Images) \\u2193 Compartilhar',
    ...   'Templo, Grécia (© Getty Images)'])
    'Templo, Grécia (© Getty Images)'
    >>> escolher_texto_descricao(['© Getty Images', 'Templo, Grécia (© Getty Images)'])
    'Templo, Grécia (© Getty Images)'
    >>> escolher_texto_descricao(['Bing © 2026 Microsoft'])
    'Bing © 2026 Microsoft'
    >>> escolher_texto_descricao([])
    ''
    """
    if not valores:
        return ""
    completos = []
    for valor in valores:
        descricao, direitos = separar_descricao_direitos(valor)
        if direitos and descricao:
            completos.append(valor)
    if completos:
        return min(completos, key=len)
    # Sem o padrão completo, devolve o texto mais informativo encontrado
    return max(valores, key=len)


def extrair_texto_da_imagem(page):
    """
    ### Extrai o texto de descrição e de direitos autorais exibido após o clique no objeto
    # Reúne os textos visíveis que contenham o símbolo © e delega a escolha do melhor.
    # Retorna string vazia se nada for localizado.
    """
    candidatos = []
    for elemento in coletar_elementos(page):
        for chave in ("texto", "title", "aria"):
            valor = " ".join((elemento.get(chave) or "").split())
            if "©" in valor and len(valor) > 10:
                candidatos.append(valor)
    return escolher_texto_descricao(candidatos)


def baixar_imagem(page, url, destino):
    """
    ### Baixa os bytes da imagem usando o contexto autenticado do navegador
    # Retorna o caminho do arquivo gravado.
    """
    resposta = page.context.request.get(url)
    if not resposta.ok:
        raise RuntimeError(f"Falha ao baixar a imagem: HTTP {resposta.status} em {url}")
    with open(destino, "wb") as arquivo:
        arquivo.write(resposta.body())
    return destino


def salvar_diagnostico(page, pasta, prefixo):
    """
    ### Salva captura de tela e HTML da página para diagnóstico
    # Útil quando o Bing altera a estrutura da página e o objeto não é localizado.
    """
    os.makedirs(pasta, exist_ok=True)
    imagem = os.path.join(pasta, f"{prefixo}.png")
    html = os.path.join(pasta, f"{prefixo}.html")
    page.screenshot(path=imagem, full_page=False)
    with open(html, "w", encoding="utf-8") as arquivo:
        arquivo.write(page.content())
    print(f"Diagnóstico salvo em: {imagem} e {html}")


def executar(alvo, saida, visivel, minimo, forcar, url=URL_BING):
    """
    ### Executa o fluxo completo no Bing e grava o texto e a imagem em 'saida'
    # Retorna 0 em caso de sucesso e 1 quando o objeto ou o botão não são localizados.
    """
    from playwright.sync_api import sync_playwright

    os.makedirs(saida, exist_ok=True)

    with sync_playwright() as playwright:
        # BING_CHROMIUM_PATH permite apontar um Chromium já instalado no sistema,
        # útil quando a revisão baixada pelo Playwright não está disponível.
        opcoes = {"headless": not visivel}
        if os.environ.get("BING_CHROMIUM_PATH"):
            opcoes["executable_path"] = os.environ["BING_CHROMIUM_PATH"]
        navegador = playwright.chromium.launch(**opcoes)
        contexto = navegador.new_context(
            locale="pt-BR",
            viewport={"width": 1440, "height": 900},
            permissions=["clipboard-read", "clipboard-write"],
            extra_http_headers={"Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"},
            accept_downloads=True,
        )
        page = contexto.new_page()
        try:
            ### Passo 1: abrir o Bing
            print(f"Abrindo {url} ...")
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)

            ### Passo 2: identificar e clicar no objeto da imagem do dia
            elementos = coletar_elementos(page)
            print(f"{len(elementos)} elementos visíveis analisados.")
            objeto, pontos = escolher_melhor(alvo, elementos, minimo=minimo)
            if objeto is None and forcar:
                objeto, pontos = escolher_melhor(alvo, elementos, minimo=0.0)
            if objeto is None:
                print(f"Objeto '{alvo}' não localizado (melhor semelhança: {pontos:.0%}).")
                print("A descrição muda diariamente; ajuste --alvo ou reduza --minimo.")
                salvar_diagnostico(page, saida, "diagnostico_home")
                return 1

            rotulo = objeto.get("texto") or objeto.get("title") or objeto.get("aria")
            print(f"Objeto identificado ({pontos:.0%} de semelhança): {rotulo}")
            page.click(f'[data-bing-idx="{objeto["idx"]}"]', timeout=15000)

            ### Passo 3: a página se altera; copiar descrição e direitos autorais
            page.wait_for_timeout(4000)
            texto_completo = extrair_texto_da_imagem(page)
            if not texto_completo:
                print("Aviso: texto com direitos autorais (©) não localizado na página.")
                texto_completo = rotulo
            descricao, direitos = separar_descricao_direitos(texto_completo)
            print(f"Descrição: {descricao}")
            print(f"Direitos autorais: {direitos or '(não identificado)'}")

            copiar_para_area_de_transferencia(page, texto_completo)
            arquivo_texto = os.path.join(saida, "descricao_e_direitos.txt")
            with open(arquivo_texto, "w", encoding="utf-8") as arquivo:
                arquivo.write(f"Descrição: {descricao}\n")
                arquivo.write(f"Direitos autorais: {direitos}\n")
                arquivo.write(f"Texto completo: {texto_completo}\n")
            print(f"Texto gravado em: {arquivo_texto}")

            ### Passo 4: clicar no botão de download (seta para baixo)
            botoes = [e for e in coletar_elementos(page) if parece_botao_download(e)]
            if not botoes:
                print("Botão de download (seta para baixo) não localizado.")
                salvar_diagnostico(page, saida, "diagnostico_pos_clique")
                return 1
            botao = botoes[0]
            print(f"Botão de download localizado: {botao.get('aria') or botao.get('title') or botao.get('id') or botao.get('cls')}")

            url_imagem = None
            try:
                # O clique pode abrir uma nova aba com a imagem ou disparar um download direto
                with contexto.expect_page(timeout=8000) as nova_aba:
                    page.click(f'[data-bing-idx="{botao["idx"]}"]', timeout=15000)
                pagina_imagem = nova_aba.value
                pagina_imagem.wait_for_load_state("domcontentloaded", timeout=30000)
                url_imagem = pagina_imagem.url
                print(f"Página da imagem aberta: {url_imagem}")
            except Exception:
                # Sem nova aba: usa o href do próprio botão ou a URL atual
                url_imagem = botao.get("href") or page.url
                print(f"Sem nova aba; usando a URL do botão: {url_imagem}")

            ### Passo 5: baixar a imagem
            if url_imagem and url_imagem.startswith("/"):
                url_imagem = "https://www.bing.com" + url_imagem
            destino = os.path.join(saida, nome_arquivo_de_url(url_imagem))
            baixar_imagem(page, url_imagem, destino)
            tamanho = os.path.getsize(destino)
            print(f"Imagem salva em: {destino} ({tamanho} bytes)")
            return 0
        finally:
            contexto.close()
            navegador.close()


def main():
    """
    #### Execução do programa
    # Interpreta os argumentos de linha de comando e dispara o fluxo no Bing.
    """
    analisador = argparse.ArgumentParser(
        description="Baixa a imagem diária do Bing com sua descrição e direitos autorais."
    )
    analisador.add_argument(
        "--alvo",
        default="O templo construído pelo mar",
        help="Texto do objeto a ser clicado na página inicial do Bing.",
    )
    analisador.add_argument(
        "--saida", default="bing_download", help="Pasta de destino do texto e da imagem."
    )
    analisador.add_argument(
        "--minimo",
        type=float,
        default=0.6,
        help="Semelhança mínima (0.0 a 1.0) para aceitar o objeto encontrado.",
    )
    analisador.add_argument(
        "--visivel", action="store_true", help="Executa com a janela do navegador visível."
    )
    analisador.add_argument(
        "--forcar",
        action="store_true",
        help="Usa o melhor candidato mesmo abaixo da semelhança mínima.",
    )
    analisador.add_argument(
        "--url", default=URL_BING, help="Endereço a ser aberto (padrão: página inicial do Bing)."
    )
    argumentos = analisador.parse_args()

    return executar(
        alvo=argumentos.alvo,
        saida=argumentos.saida,
        visivel=argumentos.visivel,
        minimo=argumentos.minimo,
        forcar=argumentos.forcar,
        url=argumentos.url,
    )


if __name__ == "__main__":
    sys.exit(main())
