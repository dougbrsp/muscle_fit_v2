import { Anchor, Text } from '@mantine/core';

/** Só link https da FatSecret (ou subdomínio); o texto e a URL vêm da API ou do espelho do motor. */
export function urlSegura(url?: string | null): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    const host = u.hostname.toLowerCase();
    const ok = u.protocol === 'https:' && (host === 'fatsecret.com' || host.endsWith('.fatsecret.com'));
    return ok ? u.href : null;
  } catch {
    return null;
  }
}

/** Atribuição exigida pela edição Basic da FatSecret. URL fora da regra: só o texto, sem link. */
export function FatSecretAttribution({ text, url }: { text: string; url?: string | null }) {
  const href = urlSegura(url);
  return href ? (
    <Anchor href={href} target="_blank" rel="noopener noreferrer" size="xs" c="var(--mf-ink-2)">
      {text}
    </Anchor>
  ) : (
    <Text size="xs" c="var(--mf-ink-2)">
      {text}
    </Text>
  );
}
