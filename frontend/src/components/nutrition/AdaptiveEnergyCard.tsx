'use client';

import { useId } from 'react';
import { Badge, Button, Card, Group, Stack, Text, Title } from '@mantine/core';
import { useDisclosure } from '@mantine/hooks';
import { ActivityDayList } from './ActivityDayList';
import { AdaptiveQualityDetails } from './AdaptiveQualityDetails';
import { fmtDate, fmtDecimal, fmtInt } from '@/lib/dashboard-format';
import { adaptiveLabel, ADAPTIVE_CODES, type AdaptiveEnergy, type AdaptiveEnergyState } from '@/lib/nutrition-dashboard';
import { formatKcal } from '@/lib/nutrition-format';
import { BRAND } from '@/theme';

export function Linha({ label, value, testId }: { label: string; value: string; testId?: string }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xs" align="flex-start">
      <Text size="sm" c="dimmed">
        {label}
      </Text>
      <Text size="sm" c={BRAND.textPrimary} ta="right" data-testid={testId}>
        {value}
      </Text>
    </Group>
  );
}

/** Cor do selo por estado (só apresentação; o estado vem pronto do motor). */
const ESTADO_AJUSTE_COR: Record<string, string> = {
  [ADAPTIVE_CODES.stateProvisional]: 'yellow',
  [ADAPTIVE_CODES.stateConfirmed]: 'green',
  [ADAPTIVE_CODES.stateNoData]: 'gray',
};

/**
 * Natureza das calorias da parcela só do app, com rótulos do espelho. Só escolhe o texto pela contagem de sessões que
 * o motor mandou (exibição); sem contagem, `null`.
 */
export function naturezaDaParcelaDoApp(s: AdaptiveEnergyState): string | null {
  const total = s.provisional_app_only_sessions ?? 0;
  const estimadas = s.provisional_app_only_estimated_sessions ?? 0;
  if (total <= 0) return null;
  const rotulo = (codigo: string) => adaptiveLabel('provisional_kcal_nature', codigo);
  if (estimadas >= total) return rotulo(ADAPTIVE_CODES.kcalNatureEstimated);
  if (estimadas <= 0) return rotulo(ADAPTIVE_CODES.kcalNatureReported);
  return `${total} sessões: ${estimadas} · ${rotulo(ADAPTIVE_CODES.kcalNatureEstimated)}; ${total - estimadas} · ${rotulo(ADAPTIVE_CODES.kcalNatureReported)}`;
}

/**
 * Confiança, última atualização e "O que falta" do gasto adaptativo (peça comum ao cartão do dashboard e à prévia do
 * plano). Só exibe o que o motor mandou.
 */
export function AdaptiveEnergyStatus({ state: s }: { state: AdaptiveEnergyState }) {
  const pendencias = s.suspension_reasons ?? [];
  const avisos = s.data_quality_flags ?? [];
  const estadoAjuste = s.activity_adjustment_state ?? null;
  const prov = s.provisional_activity_calories ?? null;
  const importada = s.provisional_imported_calories ?? 0;
  const doApp = s.provisional_app_only_calories ?? 0;
  const natureza = naturezaDaParcelaDoApp(s);
  return (
    <>
        {estadoAjuste && (
          <Group gap={6} wrap="wrap" data-testid="adaptativo-estado-ajuste">
            <Badge color={ESTADO_AJUSTE_COR[estadoAjuste] ?? 'gray'} variant="light">
              {adaptiveLabel('adjustment_state', estadoAjuste)}
            </Badge>
          </Group>
        )}
        {prov != null && (
          <>
            <Linha label={adaptiveLabel('provisional_text', 'title')} value={formatKcal(prov)} testId="adaptativo-provisorio" />
            {importada > 0 && doApp > 0 && (
              <Text size="xs" c="dimmed" data-testid="adaptativo-provisorio-origens">
                {adaptiveLabel('provisional_origin', ADAPTIVE_CODES.originImported)}: {formatKcal(importada)} · {adaptiveLabel('provisional_origin', ADAPTIVE_CODES.originAppOnly)}: {formatKcal(doApp)}
              </Text>
            )}
            {doApp > 0 && natureza && (
              <Text size="xs" c="dimmed" data-testid="adaptativo-provisorio-natureza">
                {adaptiveLabel('provisional_origin', ADAPTIVE_CODES.originAppOnly)}: {natureza}
              </Text>
            )}
          </>
        )}
        <Linha
          label="Confiança"
          value={`${adaptiveLabel('confidence_level', s.confidence_level)} (${fmtInt(s.valid_days)} de ${fmtInt(s.window_days)} dias válidos)`}
          testId="adaptativo-confianca"
        />
        <Linha label="Última atualização" value={fmtDate(s.last_update_date)} />
        <AdaptiveQualityDetails state={s} />
      {(pendencias.length > 0 || avisos.length > 0) && (
          <Stack gap={2} data-testid="adaptativo-falta">
            <Text size="sm" fw={600} c={BRAND.textPrimary}>
              O que falta
            </Text>
            {pendencias.map((p) => (
              <Text key={p.code} size="xs" c="yellow">
                {adaptiveLabel('suspension_reason', p.code)}
                {typeof p.have === 'number' && typeof p.need === 'number' ? ` (${fmtDecimal(p.have, 1)} de ${fmtDecimal(p.need, 1)})` : ''}
              </Text>
            ))}
            {avisos.map((f) => (
              <Text key={f} size="xs" c="dimmed">
                {adaptiveLabel('data_quality_flag', f)}
              </Text>
            ))}
          </Stack>
        )}
    </>
  );
}

/**
 * Gasto adaptativo: só exibe o que o motor calculou (`adaptive_energy` do dashboard). Em sombra ou em uso no plano
 * conforme `energy.adjustment_usage_label` (título e selo seguem esse campo; só caem em `energy.applied` quando ele falta). Sem o bloco, nada aparece; indisponível, só um aviso curto.
 */
export function AdaptiveEnergyCard({ energy }: { energy: AdaptiveEnergy | null | undefined }) {
  const [aberto, { toggle }] = useDisclosure(false);
  const painelId = useId();
  if (!energy) return null;
  const titulo = (
    <Group justify="space-between" gap="xs" wrap="wrap">
      <Title order={4} c={BRAND.textPrimary}>
        {energy.adjustment_usage_label || energy.applied ? 'Gasto adaptativo' : 'Gasto adaptativo (em sombra)'}
      </Title>
      {/* Um só selo de uso: o da API; o antigo (`applied`) só quando a API não manda (payload antigo). */}
      {energy.adjustment_usage_label ? (
        <Badge color="blue" variant="outline" data-testid="adaptativo-uso" title={energy.adjustment_usage ?? undefined}>
          {energy.adjustment_usage_label}
        </Badge>
      ) : (
        <Badge color="gray" variant="light" data-testid="adaptativo-selo">
          {energy.applied ? 'Em uso no seu plano' : 'Em sombra: ainda não altera suas metas'}
        </Badge>
      )}
    </Group>
  );
  const s = energy.state;
  if (!energy.available || !s) {
    return (
      <Card withBorder radius="md" bg={BRAND.bgSurface} data-testid="adaptativo-indisponivel">
        <Stack gap={6}>
          {titulo}
          <Text size="sm" c="dimmed">
            {energy.unavailable_reason_label ?? (energy.unavailable_reason ? adaptiveLabel('unavailable_reason', energy.unavailable_reason) : 'Ainda não há dados suficientes para o cálculo.')}
          </Text>
        </Stack>
      </Card>
    );
  }
  const dias = energy.days ?? [];
  return (
    <Card withBorder radius="md" bg={BRAND.bgSurface} data-testid="adaptativo-cartao">
      <Stack gap={6}>
        {titulo}
        <Linha label="Gasto adaptativo médio" value={formatKcal(s.base_tdee)} />
        {/* Com provisório, a atividade aparece (como provisória) no `AdaptiveEnergyStatus`; "hoje" ficaria "—" até confirmar. */}
        {s.provisional_activity_calories == null && <Linha label="Atividade hoje" value={formatKcal(s.activity_calories_today)} />}
        <Linha label="Média de atividade" value={formatKcal(s.average_activity_calories)} />
        <Linha label="Ajuste relativo aplicado" value={formatKcal(s.activity_adjustment)} />
        <Linha label="Gasto estimado hoje" value={formatKcal(s.estimated_tdee_today)} />
        <AdaptiveEnergyStatus state={s} />
        <Linha
          label="Peso de tendência"
          value={`${s.trend_weight_kg == null ? '-' : `${fmtDecimal(s.trend_weight_kg, 1)} kg`} · ${
            s.weight_slope_kg_per_week == null ? '-' : `${fmtDecimal(s.weight_slope_kg_per_week, 2)} kg/semana`
          }`}
        />
        {dias.length > 0 && (
          <>
            <Button variant="subtle" size="compact-xs" onClick={toggle} style={{ alignSelf: 'flex-start' }} data-testid="adaptativo-atividades-toggle" aria-expanded={aberto} aria-controls={painelId}>
              {aberto ? 'Ocultar atividades importadas' : 'Ver atividades importadas'}
            </Button>
            <div id={painelId} hidden={!aberto}>
              {aberto && (
                <Stack gap="sm" data-testid="adaptativo-atividades">
                  {dias.map((d) => (
                    <ActivityDayList key={d.day} day={d} />
                  ))}
                </Stack>
              )}
            </div>
          </>
        )}
      </Stack>
    </Card>
  );
}
