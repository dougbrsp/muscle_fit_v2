'use client';

import { IconBodyScan, IconChevronDown } from '@tabler/icons-react';
import { useId, useMemo, useState } from 'react';
import { useChartScheme } from '@/components/charts/chartTheme';
import type { MuscleMapEntry } from '@/components/MuscleBodyMap';
import { MuscleBodyMapLazy as MuscleBodyMap } from '@/components/MuscleBodyMapLazy';
import { muscleMapColors, muscleMapLegend } from '@/lib/workout-mode-types';
import styles from './workout-mode.module.css';

/**
 * "Conecte-se com os seus músculos": diagrama frente/costas do
 * `MuscleBodyMap` (o mesmo do dashboard de recuperação), com a legenda
 * Principal/Secundário dele. Uma linha de 44 px recolhida por padrão que
 * expande no lugar; fechado, o mapa nem é montado (não baixa nada).
 *
 * `subject` diz DE QUAL exercício são os músculos ("Exercício atual: Supino"
 * / "Próximo exercício: Remada"), para a tela nunca misturar grupos.
 * `openClassName` deixa a linha aberta ocupar a fileira toda (ver `.pairRow`).
 */
export function MuscleMapDisclosure({
  items,
  subject,
  title = 'Conecte-se com os seus músculos',
  defaultOpen = false,
  openClassName,
}: {
  items: MuscleMapEntry[];
  subject?: string | null;
  title?: string;
  defaultOpen?: boolean;
  openClassName?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const baseId = useId();
  const scheme = useChartScheme();
  const colors = useMemo(() => muscleMapColors(scheme), [scheme]);
  const legend = useMemo(() => muscleMapLegend(scheme), [scheme]);
  const headerId = `${baseId}-header`;
  const panelId = `${baseId}-panel`;
  if (items.length === 0) return null;

  return (
    <section
      className={open && openClassName ? `${styles.accordion} ${openClassName}` : styles.accordion}
      data-testid="muscle-map-disclosure"
    >
      <button
        type="button"
        id={headerId}
        className={styles.accordionHeader}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        <span className={styles.accordionIcon} aria-hidden="true">
          <IconBodyScan size={18} />
        </span>
        <span className={styles.accordionText}>
          <span className={styles.accordionTitle}>{title}</span>
          {subject && <span className={styles.accordionSummary}>{subject}</span>}
        </span>
        <span className={styles.accordionChevron} aria-hidden="true">
          <IconChevronDown size={18} />
        </span>
      </button>
      <div id={panelId} role="region" aria-labelledby={headerId} hidden={!open} className={styles.mapPanel}>
        {open && <MuscleBodyMap items={items} colors={colors} legend={legend} />}
      </div>
    </section>
  );
}
