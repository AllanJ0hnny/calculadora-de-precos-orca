# Calculadora de Preços — plugin para o OrcaSlicer

🇧🇷 **Feita para o público brasileiro** — em português do Brasil, em reais e com a conta de luz daqui. E funciona para todo mundo: são 23 idiomas, com a moeda acompanhando o idioma escolhido.

A Calculadora de Preços mostra quanto uma peça impressa em 3D custa de verdade e por quanto vale a pena vender. Fatia a peça no Orca e ela já lê sozinha as gramas, o tempo de impressão e o preço do filamento do seu perfil. A conta soma filamento, energia, desgaste da impressora, mão de obra de preparo e acabamento, embalagem, materiais extras, margem para falhas, taxas de venda e o lucro que você definir. O resultado fica no topo da aba: custo total e preço de venda sugerido, com gráfico da divisão dos custos (pizza, colunas ou área).

![Calculadora de Preços — feita para o público brasileiro, com gráfico da divisão dos custos](https://raw.githubusercontent.com/AllanJ0hnny/calculadora-de-precos-orca/main/imagens/imagem-promocional.png)

## O que ela faz

- **Lê o fatiamento automaticamente** — gramas, tempo e preço do filamento vêm do G-code temporário do Orca; se a leitura falhar, os campos continuam manuais e editáveis.
- **Salva a conta de cada peça** — guarde os valores pelo nome da peça e carregue de volta quando quiser. Ao abrir um projeto conhecido, aparece o avisinho **"Peça salva encontrada"** oferecendo carregar a conta dela (dá para ignorar). E dá para **exportar suas peças salvas como backup e importar em outro computador** (arquivo JSON, mesclando sem apagar nada).
- **Várias mesas de uma vez** — no "fatiar tudo", gramas e tempo de todas as mesas somam numa conta só (placa já fatiada que o Orca pula continua na soma), com o aviso de quantas mesas entraram e a linha **"Quantidade de placas (n)"** com o valor total na frente, na lista de custos. Uma setinha abre o detalhe de cada placa — nome da placa quando tiver, gramas, tempo e valor de cada uma — numa listinha com rolagem, sem esticar a tela. Somando os valores das placas, fecha o custo total. Placa fatiada sozinha mostra só ela.
- **Começa zerada** — ao abrir um projeto novo, gramas e tempo começam zerados, sem carregar valores do projeto anterior; é só fatiar, carregar uma peça salva ou digitar à mão.
- **Conta da mesa inteira** — garrafa e tampa na mesma mesa viram uma conta só, sem duplicar mão de obra. Embalagem e materiais extras são os valores do lote inteiro (10 peças com 1 parafuso cada = valor de 10 parafusos), com o aviso na tela para não errar.
- **Seletor de impressora** — escolha o modelo (várias Creality, Anycubic e outras marcas) e a potência média para o custo de energia já vem preenchida, editável. O desgaste por hora sai do valor da impressora dividido pela vida útil.
- **Do seu jeito** — tema claro, escuro ou automático acompanhando o Orca; máscara de dinheiro nos campos; nome da peça sugerido a partir do arquivo do projeto.
- **23 idiomas** — português do Brasil, português de Portugal, inglês, espanhol, francês, alemão, italiano, catalão, tcheco, húngaro, coreano, lituano, holandês, polonês, russo, sueco, turco, ucraniano, vietnamita, japonês, chinês simplificado, chinês tradicional e árabe (com a tela espelhada da direita para a esquerda). São todos os idiomas do OrcaSlicer, mais português de Portugal e árabe. O idioma inicial acompanha o do Orca.

![Funcionalidades: salvar a conta de cada peça, soma de várias mesas, backup e 23 idiomas](https://raw.githubusercontent.com/AllanJ0hnny/calculadora-de-precos-orca/main/imagens/imagem-funcionalidades.png)

Os parâmetros e as peças salvas ficam só no seu computador, na configuração do plugin. Nada sai da sua máquina.

## Como instalar

Requer OrcaSlicer 2.5.0 ou mais novo (plugins em Python).

1. Baixe o arquivo `calculadora_precos_any.py` deste repositório (ou instale pela loja de plugins do Orca Cloud).
2. No OrcaSlicer, abra **Plugins**, clique na setinha ao lado do botão de instalar e escolha **Instalar plugin local**.
3. Selecione o arquivo baixado, aceite as permissões e ative o plugin.
4. A aba **Calculadora de Preços** aparece na janela principal do Orca.

## Versão

0.8.4 · OrcaSlicer mínimo: 2.5.0

---

**In English:** Price Calculator is a free OrcaSlicer plugin made for Brazilian users — in Brazilian Portuguese, in reais, with local electricity prices — and it works for everyone, in 23 languages. It reads grams, print time and filament price straight from the slice, then adds energy, printer wear, labor, packaging, extra materials, failure margin, selling fees and your profit to show the real cost and a suggested selling price, with a cost-breakdown chart. Save each part's calculation by name and load it back anytime; when you open a known project, a "Saved part found" notice offers to load its calculation. Slicing all plates at once adds up every plate into one calculation, with a "Number of plates (n)" line showing the total and an expandable, scrollable detail of each plate (name when it has one, grams, time and cost); slicing a single plate prices just that plate. Opening a new project starts from zero. You can also export your saved parts as a backup and import them on another computer (JSON file, merged without deleting anything). Requires OrcaSlicer 2.5.0+.

---

© 2026 Allan Johnny. Plugin gratuito: pode ser usado, inclusive comercialmente, para precificar as suas próprias peças. Não republique nem redistribua este plugin (nem versão modificada dele) como se fosse seu, e não venda o plugin. Mantenha este aviso de autoria. Veja o arquivo [LICENSE](LICENSE).
