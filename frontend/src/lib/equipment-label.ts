/** Rótulo de equipamento em seletores: "Nome · Fabricante" (só o nome sem fabricante). */
export function equipmentOptionLabel(name: string, manufacturer?: string | null): string {
  const maker = manufacturer?.trim();
  return maker ? `${name} · ${maker}` : name;
}
