import { Alert, Text, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconInfoCircle } from '@tabler/icons-react';
import type { TargetBalanceRangeData, TargetBalanceRangeStatus } from '@/lib/nutrition-dashboard';
import { MOBILE_TOKENS } from '@/mobile/tokens';

/** Só apresentação: status vindo do motor -> cor Mantine e se mostra aviso. Nenhum limiar aqui. */
export function balanceRangeTone(status: TargetBalanceRangeStatus): { color: string; alert: boolean } {
  if (status === 'crosses') return { color: 'red', alert: true };
  if (status === 'near_maintenance') return { color: 'yellow', alert: true };
  return { color: 'gray', alert: false };
}

/** Faixa do balanço real da meta (#547): `null`/ausente não renderiza. */
export function TargetBalanceRange({ range }: { range: TargetBalanceRangeData | null | undefined }) {
  if (!range) return null;
  const { color, alert } = balanceRangeTone(range.status);
  if (!alert) {
    return (
      <Tooltip label={range.detail} multiline w={300} withArrow events={{ hover: true, focus: true, touch: true }}>
        <Text size="xs" c={MOBILE_TOKENS.textMuted} tabIndex={0} data-testid="target-balance-range">
          {range.label}
        </Text>
      </Tooltip>
    );
  }
  return (
    <Alert
      color={color}
      variant="light"
      p="xs"
      icon={range.status === 'crosses' ? <IconAlertTriangle size={16} /> : <IconInfoCircle size={16} />}
      title={range.label}
      role="status"
      data-testid="target-balance-range"
    >
      <Text size="xs">{range.detail}</Text>
    </Alert>
  );
}
