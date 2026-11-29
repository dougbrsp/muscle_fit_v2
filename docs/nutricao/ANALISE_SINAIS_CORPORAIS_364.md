# Análise dos sinais corporais do gasto adaptativo (issue #364, item 5)

- **Data de referência**: 28/11/2026.
- **Escopo**: documentar a origem e o papel de cada sinal do estimador de gasto adaptativo e propor o método para avaliar se tendências de composição corporal e de medidas por fita acrescentam informação. Não há avaliação quantitativa neste documento.
- **Fontes**: `docs/motores/FONTES_DA_VERDADE.md` (seção 108), `docs/nutricao/CALCULOS_NUTRI.md`, `docs/adr/0040-gasto-adaptativo-provisorio-no-mesmo-dia.md`. As linhas citadas foram conferidas em 28/11/2026 e podem deslocar com novos commits.

## 1. O que o estimador usa hoje

Arquivos em `api/app/domain/nutrition/`.

| Sinal | Origem | Como entra na conta | O que não faz |
|---|---|---|---|
| Ingestão dos dias completos | `adaptive_energy.py`: `COMPLETE_MIN_INTAKE_BMR_SHARE` (linha 108), `classify_day_with_source` (375), `_advance` (446); janela `WINDOW_DAYS` (86) | Só dia completo entra na janela; a janela exige `MIN_COMPLETE_DAYS_IN_WINDOW` (87) dias completos | Não usa dia parcial; não estima a ingestão que falta |
| Peso (tendência e inclinação) | `weight_trend.py`: `assess_window` (181) | Tendência por média móvel exponencial e inclinação na janela; `adaptive_tdee.observed_tdee` (136) converte a variação em gasto observado; histórico mínimo `MIN_HISTORY_DAYS` (checado em `adaptive_energy.py:485`) | Não separa água de tecido; a energia da variação vem do sinal de massa gorda |
| Massa gorda | `body_composition.resolved_fat_mass_kg` (129), repassada como `DayInput.fat_mass_kg` (`adaptive_energy.py:204`); sem leitura nova, mantém a anterior (449-451) | `energy_density.tissue_energy_density` (42) define a energia da variação de peso | Não entra como tendência própria; só o valor do dia define a densidade |
| Fita (pescoço, cintura, quadril) | `subject.py` (`navy_body_fat`, linha 194; `resolve_body_fat`, 195) e `body_composition.navy_body_fat` (74) | Dá o percentual de gordura quando não há bioimpedância (prioridade `BODY_FAT_METHOD_PRIORITY`, `body_composition.py:58`) e, por ele, a massa gorda e a massa livre de gordura | Não entra como sinal independente do gasto |
| Bioimpedância (percentual, massa livre de gordura, TMB da balança) | `subject.py` (campos `bioimpedance_ffm`, `scale_bmr`, linhas 84-85) | Tem prioridade sobre a fita no percentual de gordura; a massa livre de gordura alimenta a TMB | Não é série de tendência no estimador |
| Calorias ativas | `activity_energy.py` (`DayActivity.provisional_active_kcal`, 562) | O total confirmado alimenta média e calibração; o provisório alimenta só o ajuste do dia (ADR 0040) | Não usa treino só do app no confirmado |

## 2. O que as séries de composição e de fita já alimentam

- Massa gorda e massa livre de gordura (bioimpedância): densidade energética da variação de peso, TMB e, quando falta percentual, a estimativa de massa gorda.
- Cintura, pescoço e quadril: percentual de gordura pela fórmula da Marinha dos EUA, que vira massa gorda.
- Em todas, entra a leitura mais recente válida até o dia. As tendências dessas séries (inclinação da massa gorda, da massa livre de gordura ou da cintura) não entram como sinais independentes do gasto.

## 3. Dados disponíveis para avaliar

- Em produção, só o usuário 1 tem plano nutricional (leitura do Tech Lead em 2026-11-28); a contagem de pesagens, bioimpedâncias e medidas por fita por usuário não foi levantada.
- A contagem de pesagens, de bioimpedâncias e de medidas por fita NÃO foi levantada nesta entrega. Este documento não traz número de dados.

## 4. Proposta de método (proposta, sem resultado)

1. Comparação: numa mesma janela, estimar o gasto com o estimador atual e com o sinal candidato (por exemplo, a inclinação da massa gorda no lugar da inclinação do peso na conversão em gasto) e comparar cada estimativa com o gasto observado nas semanas seguintes.
2. Janela e frequência: fixar antes da medição, com base no mínimo que o estimador já exige (`WINDOW_DAYS`, `MIN_COMPLETE_DAYS_IN_WINDOW`) e numa frequência mínima de medidas do sinal candidato dentro da janela; janelas abaixo desse mínimo ficam fora da comparação.
3. Ganho: erro de previsão do gasto (por exemplo, erro absoluto médio em kcal/dia) com e sem o sinal, nas mesmas janelas.
4. Ruído: variância entre medidas repetidas do mesmo sinal em curto intervalo e sensibilidade da meta a uma única medida (variação da meta, em kcal, quando uma medida muda dentro do erro observado).
5. Critério mínimo para adotar um sinal: redução do erro de previsão maior que a variação da meta causada por uma única medida, num número de janelas e de usuários definido antes da medição. Os limiares não estão fixados aqui; dependem de decisão do Tech Lead e do usuário.

## 5. Conclusão

- A avaliação quantitativa NÃO foi feita nesta entrega.
- Com um único usuário com plano nutricional, o resultado não generaliza.
- Nenhuma mudança no estimador é recomendada agora.
- Fica como pendência registrada em issue.
