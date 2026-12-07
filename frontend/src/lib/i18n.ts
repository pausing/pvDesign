import { createContext, useContext } from "react";

export type Lang = "es" | "en";

const dict = {
  es: {
    estudioDc: "Estudio DC",
    importar: "Importar bloque",
    equipos: "Equipos y sitio",
    alternativas: "Alternativas",
    calcular: "Calcular",
    comparar: "Comparar y exportar",
    siguiente: "Siguiente",
    anterior: "Anterior",
    calcularTodo: "Calcular todo",
    exportarXlsx: "Excel .xlsx",
    exportarPvdes: ".pvdes.json",
    lint: "Observaciones",
    verify: "verify",
    ranking: "Ranking",
    capexVsPerdidas: "CAPEX vs VPN pérdidas",
    capexApilado: "CAPEX apilado por categoría",
    biblioteca: "Biblioteca de precios",
    region: "Región",
    init: "Inicializar estudio",
    bloqueActual: "Bloque actual",
    corregirHuerfanos: "Corregir huérfanos",
    eliminarDuplicados: "Eliminar duplicados",
    modulo: "Módulo",
    inversor: "Inversor / ITS",
    cajas: "Cajas",
    cables: "Cables",
    sitio: "Sitio",
    reglas: "Reglas",
    economia: "Economía",
    energia: "Energía",
    precios: "Precios",
    cumple: "Cumple",
    estimado: "ESTIMADO",
    nivel2: "Nivel 2",
  },
  en: {
    estudioDc: "DC study",
    importar: "Import block",
    equipos: "Equipment & site",
    alternativas: "Alternatives",
    calcular: "Run",
    comparar: "Compare & export",
    siguiente: "Next",
    anterior: "Back",
    calcularTodo: "Evaluate all",
    exportarXlsx: "Excel .xlsx",
    exportarPvdes: ".pvdes.json",
    lint: "Lint",
    verify: "verify",
    ranking: "Ranking",
    capexVsPerdidas: "CAPEX vs NPV of losses",
    capexApilado: "Stacked CAPEX by category",
    biblioteca: "Price library",
    region: "Region",
    init: "Initialize study",
    bloqueActual: "Current block",
    corregirHuerfanos: "Fix orphans",
    eliminarDuplicados: "Remove duplicates",
    modulo: "Module",
    inversor: "Inverter / ITS",
    cajas: "Boxes",
    cables: "Cables",
    sitio: "Site",
    reglas: "Rules",
    economia: "Economics",
    energia: "Energy",
    precios: "Prices",
    cumple: "Compliance",
    estimado: "ESTIMATED",
    nivel2: "Level 2",
  },
} as const;

export type Msg = keyof typeof dict.es;

export const I18nContext = createContext<{
  lang: Lang;
  t: (k: Msg) => string;
  setLang: (l: Lang) => void;
}>({
  lang: "es",
  t: (k) => dict.es[k],
  setLang: () => undefined,
});

export function translate(lang: Lang, k: Msg): string {
  return dict[lang][k];
}

export function useI18n() {
  return useContext(I18nContext);
}

export { dict };
