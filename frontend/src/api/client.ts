import type { Alternative, AlternativeResult, AlternativeTemplate, DcStudy, EnergyProfile, LintItem, PriceLibrary } from "../types/dcStudy";
import type {
  AssetDefinition,
  DxfInspect,
  DxfLayerMapping,
  DxfPreview,
  PlantCrs,
  ElectricalBtConfig,
  ElectricalBtPreview,
  ElectricalMvConfig,
  ElectricalMvPreview,
  PortalUser,
  CoordSpace,
  ItsConnectionPreview,
  PlantAssetImportPreview,
  PlantAssetRow,
  ItsDesign,
  ItsDistributeReport,
  ItsDistributeRequest,
  ItsOptimizePreview,
  ItsElectricalLevel,
  ItsHierarchy,
  ItsHierarchyMove,
  ItsPvBlock,
  ItsValidation,
  AppModule,
  Project,
  ProjectCreate,
  ProjectSummary,
} from "../types/project";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const isForm = typeof FormData !== "undefined" && init?.body instanceof FormData;
  if (!isForm && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(path, {
    ...init,
    headers,
  });
  if (res.status === 204) return undefined as T;
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const contentType = res.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.blob()) as T;
}

export const api = {
  me: () => request<PortalUser>("/pv/api/me"),

  listProjects: (module?: AppModule) =>
    request<ProjectSummary[]>(module ? `/pv/api/projects?module=${module}` : "/pv/api/projects"),

  getProject: (id: string) => request<Project>(`/pv/api/projects/${id}`),

  createProject: (body: ProjectCreate) =>
    request<Project>("/pv/api/projects", { method: "POST", body: JSON.stringify(body) }),

  putProject: (project: Project) =>
    request<Project>(`/pv/api/projects/${project.id}`, {
      method: "PUT",
      body: JSON.stringify(project),
    }),

  patchProject: (id: string, body: Partial<Project>) =>
    request<Project>(`/pv/api/projects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  deleteProject: (id: string) => request<void>(`/pv/api/projects/${id}`, { method: "DELETE" }),

  duplicateProject: (id: string) =>
    request<Project>(`/pv/api/projects/${id}/duplicate`, { method: "POST" }),

  importProject: (project: Project) =>
    request<Project>("/pv/api/projects/import", { method: "POST", body: JSON.stringify(project) }),

  exportCatalog: (id: string) =>
    request<{ catalog: AssetDefinition[] }>(`/pv/api/projects/${id}/catalog/export`),

  importCatalog: (id: string, catalog: AssetDefinition[]) =>
    request<{ imported: number; catalog: AssetDefinition[] }>(
      `/pv/api/projects/${id}/catalog/import`,
      { method: "POST", body: JSON.stringify({ catalog }) },
    ),

  downloadBtTemplate: (id: string) =>
    request<Blob>(`/pv/api/projects/${id}/electrical/templates/bt`),

  downloadMvTemplate: (id: string) =>
    request<Blob>(`/pv/api/projects/${id}/electrical/templates/mv`),

  parseBtElectrical: (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<{ preview: ElectricalBtPreview; config: ElectricalBtConfig }>(
      `/pv/api/projects/${id}/electrical/bt/parse`,
      { method: "POST", body },
    );
  },

  importBtElectrical: (id: string, file: File, mode: "replace" | "merge") => {
    const body = new FormData();
    body.append("file", file);
    return request<{
      mode: string;
      preview: ElectricalBtPreview;
      electrical_bt: ElectricalBtConfig;
      project: Project;
    }>(`/pv/api/projects/${id}/electrical/bt/import?mode=${mode}`, { method: "POST", body });
  },

  parseMvElectrical: (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<{ preview: ElectricalMvPreview; config: ElectricalMvConfig }>(
      `/pv/api/projects/${id}/electrical/mv/parse`,
      { method: "POST", body },
    );
  },

  getItsDesign: (id: string) => request<ItsDesign>(`/pv/api/projects/${id}/its-design`),

  putItsDesign: (id: string, design: ItsDesign) =>
    request<ItsDesign>(`/pv/api/projects/${id}/its-design`, {
      method: "PUT",
      body: JSON.stringify(design),
    }),

  createItsBlock: (id: string, body: { name?: string; notes?: string; seed?: boolean }) =>
    request<ItsPvBlock>(`/pv/api/projects/${id}/its-design/blocks`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getItsBlock: (id: string, blockId: string) =>
    request<ItsPvBlock>(`/pv/api/projects/${id}/its-design/blocks/${blockId}`),

  patchItsBlock: (id: string, blockId: string, body: Partial<ItsPvBlock>) =>
    request<ItsPvBlock>(`/pv/api/projects/${id}/its-design/blocks/${blockId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),

  deleteItsBlock: (id: string, blockId: string) =>
    request<void>(`/pv/api/projects/${id}/its-design/blocks/${blockId}`, { method: "DELETE" }),

  applyItsHierarchy: (id: string, blockId: string, hierarchy: ItsHierarchy) =>
    request<{ block: ItsPvBlock; validation: ItsValidation }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/apply-hierarchy`,
      { method: "POST", body: JSON.stringify(hierarchy) },
    ),

  moveItsHierarchy: (id: string, blockId: string, move: ItsHierarchyMove) =>
    request<{ block: ItsPvBlock; validation: ItsValidation }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/move-hierarchy`,
      { method: "POST", body: JSON.stringify(move) },
    ),

  syncItsStrings: (id: string, blockId: string) =>
    request<{ block: ItsPvBlock; validation: ItsValidation }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/sync-strings`,
      { method: "POST" },
    ),

  validateItsBlock: (id: string, blockId: string) =>
    request<ItsValidation>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/validate`),

  putItsElectricalLevels: (id: string, blockId: string, electrical_levels: ItsElectricalLevel[]) =>
    request<{ block: ItsPvBlock; validation: ItsValidation }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/electrical-levels`,
      { method: "PUT", body: JSON.stringify({ electrical_levels }) },
    ),

  addItsElectricalLevel: (id: string, blockId: string, label: string, afterId?: string) => {
    const params = new URLSearchParams({ label });
    if (afterId) params.set("after_id", afterId);
    return request<{ block: ItsPvBlock; validation: ItsValidation }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/electrical-levels?${params}`,
      { method: "POST" },
    );
  },

  downloadItsConnectionTemplate: (id: string, blockId: string) =>
    request<Blob>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/template`),

  exportItsConnections: (id: string, blockId: string) =>
    request<Blob>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/export`),

  parseItsConnections: (id: string, blockId: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<{ preview: ItsConnectionPreview; parent_of: Record<string, string> }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/parse`,
      { method: "POST", body },
    );
  },

  importItsConnections: (id: string, blockId: string, file: File, mode: "replace" | "merge") => {
    const body = new FormData();
    body.append("file", file);
    return request<{
      applied: boolean;
      mode?: string;
      preview: ItsConnectionPreview;
      block: ItsPvBlock;
      validation?: ItsValidation;
    }>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/import?mode=${mode}`, {
      method: "POST",
      body,
    });
  },

  distributeItsTrackers: (id: string, blockId: string, body: ItsDistributeRequest) =>
    request<{
      applied: boolean;
      block: ItsPvBlock;
      validation: ItsValidation;
      report: ItsDistributeReport;
      cable_metric: string;
    }>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/distribute`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  autoAssignItsConnections: (id: string, blockId: string, levelId?: string | null) =>
    request<{
      block: ItsPvBlock;
      validation: ItsValidation;
      unassigned: Record<string, string[]>;
      unassigned_count: number;
      cable_metric: string;
    }>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/auto-assign`, {
      method: "POST",
      body: JSON.stringify({ level_id: levelId ?? null }),
    }),

  optimizeItsConnections: (
    id: string,
    blockId: string,
    body: {
      level_id?: string | null;
      max_inputs?: number | null;
      string_cable_cost_per_m: number;
      downstream_cable_cost_per_m: number;
      box_cost: number;
      extra_boxes: number;
      box_count?: number | null;
      optimize_downstream: boolean;
      seed?: number;
      apply: boolean;
    },
  ) =>
    request<{
      applied: boolean;
      block: ItsPvBlock;
      preview: ItsOptimizePreview;
      validation: ItsValidation;
      cable_metric: string;
    }>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/connections/optimize`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  listPlantAssets: (id: string, blockId?: string) => {
    const q = blockId ? `?block_id=${encodeURIComponent(blockId)}` : "";
    return request<{ coord_space: CoordSpace; count: number; assets: PlantAssetRow[] }>(
      `/pv/api/projects/${id}/assets${q}`,
    );
  },

  exportPlantAssets: (id: string, coord?: CoordSpace) =>
    request<Blob>(`/pv/api/projects/${id}/assets/export${coord ? `?coord=${coord}` : ""}`),

  parsePlantAssets: (id: string, file: File, coord?: CoordSpace) => {
    const body = new FormData();
    body.append("file", file);
    const q = coord ? `?coord=${coord}` : "";
    return request<PlantAssetImportPreview>(`/pv/api/projects/${id}/assets/parse${q}`, { method: "POST", body });
  },

  importPlantAssets: (
    id: string,
    file: File,
    opts?: { coord?: CoordSpace; updateExisting?: boolean; createNew?: boolean; deleteMissing?: boolean },
  ) => {
    const body = new FormData();
    body.append("file", file);
    const params = new URLSearchParams();
    if (opts?.coord) params.set("coord", opts.coord);
    if (opts?.updateExisting === false) params.set("update_existing", "false");
    if (opts?.createNew === false) params.set("create_new", "false");
    if (opts?.deleteMissing) params.set("delete_missing", "true");
    const q = params.toString() ? `?${params}` : "";
    return request<{
      applied: boolean;
      preview: PlantAssetImportPreview;
      project: Project;
      created_ids?: string[];
      deleted_ids?: string[];
    }>(`/pv/api/projects/${id}/assets/import${q}`, { method: "POST", body });
  },

  inspectDxf: (id: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<DxfInspect>(`/pv/api/projects/${id}/dxf/inspect`, { method: "POST", body });
  },

  previewDxf: (
    id: string,
    body: {
      token: string;
      epsg: number;
      mapping: DxfLayerMapping;
      strings_by_type: Record<string, number>;
      default_strings: number;
      default_length_m: number;
      default_width_m: number;
      current_block_only: boolean;
      import_boxes: boolean;
      block_id?: string | null;
    },
  ) =>
    request<{ preview: DxfPreview; token: string }>(`/pv/api/projects/${id}/dxf/preview`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  applyDxf: (
    id: string,
    body: {
      token: string;
      epsg: number;
      mapping: DxfLayerMapping;
      strings_by_type: Record<string, number>;
      default_strings: number;
      default_length_m: number;
      default_width_m: number;
      current_block_only: boolean;
      import_boxes: boolean;
      block_id?: string | null;
    },
  ) =>
    request<{ applied: boolean; preview: DxfPreview; project: Project; crs: PlantCrs | null }>(
      `/pv/api/projects/${id}/dxf/apply`,
      { method: "POST", body: JSON.stringify(body) },
    ),

  importMvElectrical: (id: string, file: File, mode: "replace" | "merge") => {
    const body = new FormData();
    body.append("file", file);
    return request<{
      mode: string;
      preview: ElectricalMvPreview;
      electrical_mv: ElectricalMvConfig;
      project: Project;
    }>(`/pv/api/projects/${id}/electrical/mv/import?mode=${mode}`, { method: "POST", body });
  },

  getDcStudy: (id: string, blockId: string) =>
    request<DcStudy | null>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study`),

  putDcStudy: (id: string, blockId: string, study: DcStudy) =>
    request<DcStudy>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study`, {
      method: "PUT",
      body: JSON.stringify(study),
    }),

  initDcStudy: (id: string, blockId: string, body?: { price_library_id?: string; region?: string; template_ids?: string[] }) =>
    request<DcStudy>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/init`, {
      method: "POST",
      body: JSON.stringify(body ?? {}),
    }),

  lintDcStudy: (id: string, blockId: string) =>
    request<LintItem[]>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/lint`, { method: "POST" }),

  fixDcStudy: (id: string, blockId: string, code: string) =>
    request<{ block: ItsPvBlock; lint: LintItem[] }>(
      `/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/fix`,
      { method: "POST", body: JSON.stringify({ code }) },
    ),

  runDcStudy: (id: string, blockId: string, alternativeIds?: string[]) =>
    request<AlternativeResult[]>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/run`, {
      method: "POST",
      body: JSON.stringify({ alternative_ids: alternativeIds ?? null }),
    }),

  exportDcStudyXlsx: (id: string, blockId: string) =>
    request<Blob>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/export/xlsx`),

  dcStudyTemplates: (id: string, blockId: string) =>
    request<AlternativeTemplate[]>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/templates`),

  addDcAlternative: (id: string, blockId: string, templateId: string) =>
    request<Alternative>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/alternatives`, {
      method: "POST",
      body: JSON.stringify({ template_id: templateId }),
    }),

  cloneDcAlternative: (id: string, blockId: string, aid: string) =>
    request<Alternative>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/alternatives/${aid}/clone`, {
      method: "POST",
    }),

  deleteDcAlternative: (id: string, blockId: string, aid: string) =>
    request<void>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/alternatives/${aid}`, {
      method: "DELETE",
    }),

  uploadPvsyst: (id: string, blockId: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<EnergyProfile>(`/pv/api/projects/${id}/its-design/blocks/${blockId}/dc-study/energy/pvsyst`, {
      method: "POST",
      body,
    });
  },

  listPriceLibraries: () => request<{ id: string; name: string; region_default: string; n_items: number }[]>("/pv/api/price-libraries"),

  getPriceLibrary: (lid: string) => request<PriceLibrary>(`/pv/api/price-libraries/${lid}`),

  putPriceLibrary: (lib: PriceLibrary) =>
    request<PriceLibrary>(`/pv/api/price-libraries/${lib.id}`, { method: "PUT", body: JSON.stringify(lib) }),

  exportPriceLibrary: (lid: string) => request<Blob>(`/pv/api/price-libraries/${lid}/export`),

  importPriceLibrary: (lid: string, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<PriceLibrary>(`/pv/api/price-libraries/${lid}/import`, { method: "POST", body });
  },
};

export function downloadBlob(filename: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function downloadJson(filename: string, data: unknown) {
  downloadBlob(filename, new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
}

export function pickJsonFile(): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "application/json,.json,.pvdes.json";
    input.onchange = () => {
      const file = input.files?.[0];
      if (!file) {
        reject(new Error("No file selected"));
        return;
      }
      file
        .text()
        .then((text) => resolve(JSON.parse(text) as unknown))
        .catch(reject);
    };
    input.click();
  });
}
