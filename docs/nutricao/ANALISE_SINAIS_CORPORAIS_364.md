# Análise dos sinais corporais do gasto adaptativo (issue #364, item 5)

- **Data de referência**: 28/11/2026; referências ao código conferidas em 29/11/2026. O levantamento de dados é de 28/11/2026, sem nova leitura de produção.
- **Escopo**: documentar a origem e o papel de cada sinal do estimador de gasto adaptativo, propor o método para avaliar se tendências de composição corporal e de medidas por fita acrescentam informação e registrar se os dados de produção permitem essa avaliação.
- **Fontes**: `docs/motores/FONTES_DA_VERDADE.md` (seção 108), `docs/nutricao/CALCULOS_NUTRI.md`, `docs/adr/0040-gasto-adaptativo-provisorio-no-mesmo-dia.md`. O código é citado por nome de símbolo, não por número de linha.

## 1. O que o estimador usa hoje

Arquivos em `api/app/domain/nutrition/`.

| Sinal | Origem | Como entra na conta | O que não faz |
|---|---|---|---|
| Ingestão dos dias completos | `adaptive_energy.py`: `COMPLETE_MIN_INTAKE_BMR_SHARE`, `classify_day_with_source`, `_advance`; janela `WINDOW_DAYS` (igual a `weight_trend.TREND_WINDOW_DAYS`) | Só dia completo entra na janela; a janela exige `MIN_COMPLETE_DAYS_IN_WINDOW` dias completos | Não usa dia parcial; não estima a ingestão que falta |
| Peso (tendência e inclinação) | `weight_trend.py`: `trend_step` (média móvel exponencial, `WEIGHT_ALPHA`) e `assess_window` (inclinação da janela e suficiência) | Em `adaptive_energy._advance`, o gasto observado é a ingestão média dos dias completos menos a inclinação do peso (kg/dia) vezes a densidade do tecido. Exige `MIN_HISTORY_DAYS` de histórico de peso e `MIN_WEIGHINS_PER_WEEK` pesagens por semana | Não separa água de tecido; a energia da variação vem do sinal de massa gorda |
| Massa gorda | `body_composition.resolved_fat_mass_kg`, repassada como `DayInput.fat_mass_kg`; sem leitura nova, `_advance` mantém a do estado anterior | `energy_density.tissue_energy_density` define a energia da variação de peso (fração de gordura `fat_share_of_weight_change`, constante `FORBES_CONSTANT_KG`); sem massa gorda a atualização é suspensa (`REASON_FAT_MASS_MISSING`) | Não entra como tendência própria; só o valor do dia define a densidade |
| Fita (pescoço, cintura, quadril) | `subject.resolve_subject` chama `body_composition.navy_body_fat` e `body_composition.resolve_body_fat`; `subject.NAVY_SITE_FIELDS` liga os locais da fita aos campos da fórmula | Dá o percentual de gordura quando não há bioimpedância (prioridade `BODY_FAT_METHOD_PRIORITY`) e, por ele, a massa gorda e a massa livre de gordura | Não entra como sinal independente do gasto |
| Bioimpedância (percentual, massa livre de gordura, TMB da balança) | `subject.SubjectReadings` (campos `bioimpedance_body_fat`, `bioimpedance_ffm`, `scale_bmr`) | Tem prioridade sobre a fita no percentual de gordura; a massa livre de gordura alimenta a TMB (`bmr.py`, via `resolved_ffm_kg`) | Não é série de tendência no estimador |
| Calorias ativas | `activity_energy.py`: `DayActivity.active_kcal` (confirmado) e `DayActivity.provisional_active_kcal` | O total confirmado alimenta média e calibração; o provisório alimenta só o ajuste do dia (ADR 0040) | Não usa treino só do app no confirmado |

Nota: `adaptive_tdee.observed_tdee` calcula o gasto observado do painel (`dashboard.py`), não o do estimador adaptativo; o estimador usa a conta própria de `adaptive_energy._advance`.

### Fórmula por fita: medidas que o código exige

`body_composition.navy_body_fat` (Marinha dos EUA) devolve `None` quando falta qualquer item exigido:

- altura válida (`height_is_valid`) do perfil;
- pescoço e cintura (a cintura é o abdômen no homem) para qualquer sexo;
- quadril, só para sexo feminino;
- sexo masculino ou feminino (outro ou ausente devolve `None`);
- circunferência positiva (homem: cintura menos pescoço; mulher: cintura mais quadril menos pescoço).

O percentual resultante só vira massa gorda se estiver em `BODY_FAT_RANGE_VALID` (`body_fat_is_valid`). Sem pescoço, a fórmula não roda, para os dois sexos.

## 2. O que as séries de composição e de fita já alimentam

- Massa gorda e massa livre de gordura (bioimpedância): densidade energética da variação de peso, TMB e, quando falta percentual, a estimativa de massa gorda.
- Cintura, pescoço e quadril: percentual de gordura pela fórmula da Marinha dos EUA, que vira massa gorda.
- Em todas, entra a leitura mais recente válida até o dia (`subject.latest_valid`). As tendências dessas séries (inclinação da massa gorda, da massa livre de gordura ou da cintura) não entram como sinais independentes do gasto.

## 3. Levantamento de dados em produção (2026-11-28)

Contagens medidas pelo Tech Lead por leitura (SELECT) do banco de produção, transcritas sem alteração:

- 4 usuários no total; só 1 (usuário 1) tem plano nutricional: publicado no modo `explicit_training` e um rascunho em `adaptive_balance`.
- Usuário 1: 26 dias com refeição registrada, entre 18/10/2026 e 28/11/2026.
- 56 leituras de composição corporal.
- Medidas por fita: 11 de cintura e 11 de quadril; nenhuma de pescoço.
- Nenhum plano adaptativo publicado em produção: o ajuste provisório só aparece em simulação (prévia).

## 4. Proposta de método (proposta, sem resultado)

1. Comparação: numa mesma janela, estimar o gasto com o estimador atual e com o sinal candidato (por exemplo, a inclinação da massa gorda no lugar da inclinação do peso na conversão em gasto) e comparar cada estimativa com o gasto observado nas semanas seguintes.
2. Janela e frequência: fixar antes da medição, com base no mínimo que o estimador já exige (`WINDOW_DAYS`, `MIN_COMPLETE_DAYS_IN_WINDOW`) e numa frequência mínima de medidas do sinal candidato dentro da janela; janelas abaixo desse mínimo ficam fora da comparação.
3. Ganho: erro de previsão do gasto (por exemplo, erro absoluto médio em kcal/dia) com e sem o sinal, nas mesmas janelas.
4. Ruído: variância entre medidas repetidas do mesmo sinal em curto intervalo e sensibilidade da meta a uma única medida (variação da meta, em kcal, quando uma medida muda dentro do erro observado).
5. Critério mínimo para adotar um sinal: redução do erro de previsão maior que a variação da meta causada por uma única medida, num número de janelas e de usuários definido antes da medição. Os limiares não estão fixados aqui; dependem de decisão do Tech Lead e do usuário.

## 5. Conclusão

Com os volumes do levantamento (seção 3), a avaliação quantitativa em janelas independentes proposta na seção 4 não é possível:

- Há um único usuário com plano nutricional, e nenhum com plano adaptativo publicado; o resultado não generalizaria e não há gasto adaptativo real para comparar.
- O diário do usuário 1 cobre cerca de 6 semanas (de 18/10/2026 a 28/11/2026), com 26 dias registrados. Uma janela do estimador tem `WINDOW_DAYS` dias (3 semanas) e a comparação pede as semanas seguintes; cabe no máximo uma janela com seguimento, sem repetição independente.
- Há 11 medidas de cintura e 11 de quadril em todo o histórico, menos do que as semanas necessárias para separar tendência de ruído com mais de uma medida por janela.
- Não há medida de pescoço, que a fórmula por fita exige (seção 1); sem ela o percentual de gordura por fita não é calculado para nenhum sexo.

Os sinais de composição corporal e de fita continuam FORA do estimador, como a #364 decidiu. Nenhuma mudança no estimador é recomendada agora.

## 6. Critério mínimo para refazer a avaliação

Valores que vêm do código ou do método da seção 4:

- Janela do estimador: `WINDOW_DAYS` = 21 dias (3 semanas) (conferido em 2026-11-29).
- Mínimo de dias completos por janela: `MIN_COMPLETE_DAYS_IN_WINDOW` = 14 (conferido em 2026-11-29).
- Mínimo de histórico de peso: `MIN_HISTORY_DAYS` = 14 dias (conferido em 2026-11-29); mínimo de pesagens: `MIN_WEIGHINS_PER_WEEK` = 2 por semana (conferido em 2026-11-29).
- Cada janela precisa de seguimento posterior para comparar o gasto previsto com o observado (seção 4, item 1); com janela e seguimento de mesmo tamanho, uma janela independente ocupa 6 semanas.

Valores que o método não define; proposta do Tech Lead, a confirmar pelo usuário:

- Usuários: pelo menos 5 com plano adaptativo publicado (proposta do Tech Lead, a confirmar pelo usuário).
- Semanas de diário por usuário: pelo menos 12, com `MIN_COMPLETE_DAYS_IN_WINDOW` dias completos em cada janela de `WINDOW_DAYS` dias, para ter pelo menos 2 janelas independentes de 6 semanas (proposta do Tech Lead, a confirmar pelo usuário).
- Medidas por sinal candidato: pelo menos 2 por janela de `WINDOW_DAYS` dias (uma delas perto do início e outra perto do fim) e, para a fita, as três medidas que a fórmula exige (pescoço, cintura e, para sexo feminino, quadril) tiradas na mesma data (proposta do Tech Lead, a confirmar pelo usuário).
- Limiares de adoção (redução do erro de previsão e número de janelas): continuam por decidir, como na seção 4, item 5.

Enquanto o critério não for atingido, o documento não deve ser reaberto para avaliação quantitativa.
