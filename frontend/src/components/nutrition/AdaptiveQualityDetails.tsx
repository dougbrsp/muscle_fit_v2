'use client';

import { useId } from 'react';
import { Button, Stack, Text } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { fmtDate, fmtDecimal, fmtInt } from '@/lib/dashboard-format';
import { adaptiveLabel, type AdaptiveEnergyState } from '@/lib/nutrition-dashboard';
import { formatKcal } from '@/lib/nutrition-format';
import { BRAND } from '@/theme';

function Item({ label, value, testId }: { label: string; value: string; testId: string }) {
  return (
    <Text size="xs" c="dimmed" data-testid={testId}>
      {label}: <Text span size="xs" c={BRAND.textPrimary}>{value}</Text>
    </Text>
  );
}

/**
 * "Por que essa confiança?": motivos da qualidade, incerteza, lacuna de pesagem, idade da estimativa, eventos do plano
 * e dias de fase fora do cálculo, tudo pronto do motor (`AdaptiveEnergyState`, adaptive-v3+). Só formata; sem nenhum
 * dos campos (payload antigo), não aparece.
 */
export function AdaptiveQualityDetails({ state: s }: { state: AdaptiveEnergyState }) {
  const [aberto, { toggle }] = useDisclosure(false);
  const painelId = useId();
  const motivos = s.quality_reasons ?? [];
  const eventos = s.plan_events ?? [];
  const degraus = (s.event_steps_kg ?? []).filter((d) => d.kg != null);
  const fases = s.phase_excluded_days ?? [];
  const temAlgo =
    motivos.length > 0 ||
    eventos.length > 0 ||
    degraus.length > 0 ||
    fases.length > 0 ||
    s.window_selection_reason != null ||
    s.observed_uncertainty_kcal != null ||
    s.max_weighin_gap_days != null ||
    s.estimate_age_days != null;
  if (!temAlgo) return null;
  return (
    <>
      <Button
        variant="subtle"
        size="compact-xs"
        onClick={toggle}
        style={{ alignSelf: 'flex-start' }}
        data-testid="adaptativo-qualidade-toggle"
        aria-expanded={aberto}
        aria-controls={painelId}
      >
        {aberto ? 'Ocultar detalhes da confiança' : 'Por que essa confiança?'}
      </Button>
      <div id={painelId} hidden={!aberto}>
        {aberto && (
          <Stack gap={2} data-testid="adaptativo-qualidade">
            {motivos.length > 0 && (
              <>
                <Text size="xs" fw={600} c={BRAND.textPrimary}>
                  O que limita a confiança
                </Text>
                {motivos.map((m) => (
                  <Text key={m} size="xs" c="yellow" data-testid="adaptativo-qualidade-motivo">
                    {adaptiveLabel('quality_component', m)}
                  </Text>
                ))}
              </>
            )}
            {s.window_selection_reason != null && (
              <Item label="Janela usada" value={adaptiveLabel('window_selection_reason', s.window_selection_reason)} testId="adaptativo-qualidade-janela" />
            )}
            {s.observed_uncertainty_kcal != null && (
              <Item label="Incerteza do gasto observado" value={`± ${formatKcal(s.observed_uncertainty_kcal)}`} testId="adaptativo-qualidade-incerteza" />
            )}
            {s.max_weighin_gap_days != null && (
              <Item label="Maior intervalo sem pesagem" value={`${fmtInt(s.max_weighin_gap_days)} dia(s)`} testId="adaptativo-qualidade-lacuna" />
            )}
            {s.estimate_age_days != null && (
              <Item label="Idade da estimativa" value={`${fmtInt(s.estimate_age_days)} dia(s)`} testId="adaptativo-qualidade-idade" />
            )}
            {eventos.map((e) => (
              <Item key={`${e.date}-${e.kind}`} label={`Mudança no plano em ${fmtDate(e.date)}`} value={adaptiveLabel('plan_event_kind', e.kind)} testId="adaptativo-qualidade-evento" />
            ))}
            {degraus.map((d) => (
              <Item key={d.date} label={`Degrau de peso fora da tendência em ${fmtDate(d.date)}`} value={`${fmtDecimal(d.kg, 1)} kg`} testId="adaptativo-qualidade-degrau" />
            ))}
            {fases.length > 0 && (
              <Item label="Dias de refeed ou pausa de dieta fora do cálculo" value={fases.map((d) => fmtDate(d)).join(', ')} testId="adaptativo-qualidade-fases" />
            )}
          </Stack>
        )}
      </div>
    </>
  );
}
