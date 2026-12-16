'use client';

import { Card, Stack, Text, Title } from '@mantine/core';
import { fmtDecimal, fmtInt } from '@/lib/dashboard-format';
import { adaptiveLabel, type AdaptiveEnergy, type AdaptiveEnergyState, type AverageTarget } from '@/lib/nutrition-dashboard';
import { formatKcal, formatShareAsPercent } from '@/lib/nutrition-format';
import { BRAND } from '@/theme';

const SEM_DADO = 'sem dado suficiente';
const DETALHE_FUTURO = 'detalhe disponível a partir da próxima atualização do gasto';

function Passo({ titulo, testId, children }: { titulo: string; testId: string; children: React.ReactNode }) {
  return (
    <li data-testid={testId} style={{ marginBottom: 10 }}>
      <Text size="sm" fw={600} c={BRAND.textPrimary}>
        {titulo}
      </Text>
      {children}
    </li>
  );
}

const Linha = ({ children, testId }: { children: React.ReactNode; testId?: string }) => (
  <Text size="sm" c="dimmed" data-testid={testId}>
    {children}
  </Text>
);

/**
 * Passos do cálculo do gasto adaptativo com os números reais do usuário. Só formata valores prontos do motor
 * (`AdaptiveEnergyState`); nenhuma conta aqui, a equação é montada com os termos que o backend mandou.
 */
export function AdaptiveCalculationSteps({ state: s, averageTarget }: { state: AdaptiveEnergyState; averageTarget?: AverageTarget | null }) {
  const t = s.observed_terms ?? null;
  const componentes = Object.entries(s.quality_components ?? {}).filter(([, v]) => v != null);
  // Dia antigo: gasto observado existe, mas sem os termos (gravados só a partir de agora).
  const semTermos = t == null && s.observed_tdee != null ? DETALHE_FUTURO : SEM_DADO;
  const pendencias = s.suspension_reasons ?? [];
  return (
    <ol style={{ margin: 0, paddingLeft: 20 }} data-testid="calculo-passos">
      <Passo titulo="Ingestão média" testId="calculo-passo-ingestao">
        <Linha testId="calculo-ingestao">
          {t?.intake_mean_kcal != null
            ? `${formatKcal(t.intake_mean_kcal)} por dia, média de ${fmtInt(t.intake_days)} dia(s) com diário completo.`
            : semTermos}
        </Linha>
      </Passo>
      <Passo titulo="Variação do peso × densidade de energia" testId="calculo-passo-termo">
        <Linha testId="calculo-termo">
          {t?.slope_term_kcal != null
            ? `Ritmo da janela do adaptativo${s.window_days != null ? ` (${fmtInt(s.window_days)} dias)` : ''}: ${t.slope_kg_per_week == null ? '-' : `${fmtDecimal(t.slope_kg_per_week, 2)} kg/semana`} (${fmtDecimal(t.slope_kg_per_day, 3)} kg/dia) × ${fmtDecimal(t.energy_density_kcal_per_kg, 0)} kcal/kg = ${formatKcal(t.slope_term_kcal)} por dia.`
            : semTermos}
        </Linha>
      </Passo>
      <Passo titulo="Gasto observado" testId="calculo-passo-observado">
        <Linha testId="calculo-observado">
          {t?.intake_mean_kcal != null && t.slope_term_kcal != null && s.observed_tdee != null
            ? `${formatKcal(t.intake_mean_kcal)} − (${formatKcal(t.slope_term_kcal)}) = ${formatKcal(s.observed_tdee)}${
                s.observed_uncertainty_kcal != null ? ` (± ${formatKcal(s.observed_uncertainty_kcal)})` : ''
              }`
            : semTermos}
        </Linha>
      </Passo>
      <Passo titulo="Suavização" testId="calculo-passo-suavizado">
        <Linha testId="calculo-suavizado">
          {s.adaptive_tdee != null ? `O gasto observado é suavizado no tempo e vira o adaptativo: ${formatKcal(s.adaptive_tdee)}.` : SEM_DADO}
        </Linha>
      </Passo>
      <Passo titulo="Mistura com a estimativa pela fórmula" testId="calculo-passo-mistura">
        <Linha testId="calculo-mistura">
          {s.mix_weight != null
            ? `Adaptativo ${formatKcal(s.adaptive_tdee)} com peso de ${formatShareAsPercent(s.mix_weight, 0)} e fórmula ${formatKcal(s.bootstrap_mean_tdee)}: base usada ${formatKcal(s.base_tdee)}.`
            : SEM_DADO}
        </Linha>
      </Passo>
      {averageTarget?.kcal != null && (
        <Passo titulo="Meta média no período" testId="calculo-passo-meta-media">
          <Linha testId="calculo-meta-media">
            {`${formatKcal(averageTarget.kcal)} por dia${averageTarget.window_days != null ? `, média dos últimos ${fmtInt(averageTarget.window_days)} dias` : ''}${
              averageTarget.days_with_target != null ? ` (${fmtInt(averageTarget.days_with_target)} dia(s) com meta)` : ''
            }.`}
          </Linha>
        </Passo>
      )}
      <Passo titulo="Qualidade e confiança" testId="calculo-passo-qualidade">
        <Linha testId="calculo-confianca">
          {s.confidence != null || s.confidence_level != null
            ? `Confiança ${adaptiveLabel('confidence_level', s.confidence_level)} (${formatShareAsPercent(s.confidence, 0)}), a menor nota entre os componentes.`
            : SEM_DADO}
        </Linha>
        {componentes.map(([k, v]) => (
          <Linha key={k} testId="calculo-componente">
            {adaptiveLabel('quality_component', k)} {formatShareAsPercent(v, 0)}
          </Linha>
        ))}
      </Passo>
      <Passo titulo="Janela de dados" testId="calculo-passo-janela">
        <Linha testId="calculo-janela">
          {s.window_days != null || s.window_selection_reason != null
            ? `${s.window_days != null ? `${fmtInt(s.window_days)} dias. ` : ''}${s.window_selection_reason ? adaptiveLabel('window_selection_reason', s.window_selection_reason) : ''}`.trim()
            : SEM_DADO}
        </Linha>
      </Passo>
      {pendencias.length > 0 && (
        <Passo titulo="Por que o cálculo está limitado" testId="calculo-passo-suspensao">
          {pendencias.map((p) => (
            <Text key={p.code} size="sm" c="orange.8" data-testid="calculo-suspensao">
              {adaptiveLabel('suspension_reason', p.code)}
              {typeof p.have === 'number' && typeof p.need === 'number' ? ` (${fmtDecimal(p.have, 1)} de ${fmtDecimal(p.need, 1)})` : ''}
            </Text>
          ))}
        </Passo>
      )}
    </ol>
  );
}

/** Seção "Como o seu gasto adaptativo é calculado". Sem estado (sem dados), mostra o estado vazio. */
export function AdaptiveCalculationDetails({ energy, bare = false, averageTarget }: { energy: AdaptiveEnergy | null | undefined; bare?: boolean; averageTarget?: AverageTarget | null }) {
  const s = energy?.available ? energy.state : null;
  const corpo = s ? (
    <AdaptiveCalculationSteps state={s} averageTarget={averageTarget} />
  ) : (
    <Text size="sm" c="dimmed" data-testid="calculo-vazio">
      Ainda não há dados suficientes para detalhar o cálculo do gasto adaptativo.
    </Text>
  );
  if (bare) return corpo;
  return (
    <Card withBorder radius="md" bg={BRAND.bgSurface} data-testid="calculo-cartao">
      <Stack gap={6}>
        <Title order={4} c={BRAND.textPrimary}>
          Como o seu gasto adaptativo é calculado
        </Title>
        {corpo}
      </Stack>
    </Card>
  );
}
