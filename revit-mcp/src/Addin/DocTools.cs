using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>Folhas, tabelas e exportações (PDF, DWG, IFC).</summary>
    internal static class DocTools
    {
        private static readonly HashSet<string> Names = new HashSet<string>
        { "list_sheets", "set_sheet_params", "read_schedule", "export_pdf", "export_dwg", "export_ifc", "list_export_setups" };
        public static bool Handles(string tool) => Names.Contains(tool);

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            var doc = Extra.Doc(app);
            switch (tool)
            {
                case "list_sheets": return ListSheets(doc, a);
                case "set_sheet_params": return SetSheets(doc, a);
                case "read_schedule": return ReadSchedule(doc, a);
                case "export_pdf": return ExportPdf(doc, a);
                case "export_dwg": return ExportDwg(doc, a);
                case "export_ifc": return ExportIfc(app.ActiveUIDocument, a);
                case "list_export_setups": return Setups(doc);
                default: throw new ArgumentException(tool);
            }
        }

        // ================= folhas =================

        private static List<ViewSheet> Sheets(Document doc) =>
            new FilteredElementCollector(doc).OfClass(typeof(ViewSheet)).Cast<ViewSheet>()
                .Where(s => !s.IsTemplate).OrderBy(s => s.SheetNumber).ToList();

        private static object ListSheets(Document doc, JsonElement a)
        {
            string has = U.Str(a, "contains");
            var fields = U.StrList(a, "fields");
            return Sheets(doc)
                .Where(s => has == null || (s.SheetNumber + " " + s.Name).IndexOf(has, StringComparison.OrdinalIgnoreCase) >= 0)
                .Select(s =>
                {
                    var rev = doc.GetElement(s.GetCurrentRevision()) as Revision;
                    var d = new Dictionary<string, object>
                    {
                        ["id"] = s.Id.Value,
                        ["number"] = s.SheetNumber,
                        ["name"] = s.Name,
                        ["placeholder"] = s.IsPlaceholder ? true : null,
                        ["views"] = s.GetAllPlacedViews().Count,
                        ["current_revision"] = rev == null ? null : $"{s.GetRevisionNumberOnSheet(rev.Id)} - {rev.Description}",
                    };
                    foreach (var f in fields) d[f] = U.Display(U.FindParam(s, f, null));
                    return d;
                }).ToList();
        }

        private static object SetSheets(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            var plan = new List<(ViewSheet s, string number, string name, Dictionary<string, string> pars)>();

            if (U.Has(a, "changes"))
            {
                foreach (var c in a.GetProperty("changes").EnumerateArray())
                {
                    var s = U.Get(doc, U.Id(c, "sheet_id")) as ViewSheet ?? throw new ArgumentException("sheet_id não é uma folha.");
                    var pars = new Dictionary<string, string>();
                    if (U.Has(c, "params"))
                        foreach (var p in c.GetProperty("params").EnumerateObject()) pars[p.Name] = p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() : p.Value.ToString();
                    plan.Add((s, U.Str(c, "number"), U.Str(c, "name"), pars));
                }
            }
            else
            {
                var ids = U.Ids(a, "sheet_ids");
                string find = U.Str(a, "find"), repl = U.Str(a, "replace") ?? "";
                string field = (U.Str(a, "field", "name") ?? "name").ToLowerInvariant();
                string param = U.Str(a, "parameter"), value = U.Str(a, "value");
                foreach (var id in ids)
                {
                    var s = doc.GetElement(id) as ViewSheet ?? throw new ArgumentException($"{id.Value} não é uma folha.");
                    var pars = new Dictionary<string, string>();
                    string number = null, name = null;
                    if (param != null) pars[param] = value ?? "";
                    if (find != null)
                    {
                        if (field == "number") number = s.SheetNumber.Replace(find, repl);
                        else if (field == "name") name = s.Name.Replace(find, repl);
                        else
                        {
                            var cur = U.Display(U.FindParam(s, U.Str(a, "field"), null)) ?? "";
                            pars[U.Str(a, "field")] = cur.Replace(find, repl);
                        }
                    }
                    plan.Add((s, number, name, pars));
                }
            }

            var (rows, warnings, rolled) = U.SafeTxn(doc, "folhas", dry, () =>
            {
                var res = new List<object>();
                foreach (var (s, number, name, pars) in plan)
                {
                    string n0 = s.SheetNumber, m0 = s.Name;
                    var errs = new List<string>();
                    if (number != null && number != s.SheetNumber) s.SheetNumber = number;
                    if (name != null && name != s.Name) s.Name = name;
                    var changed = new Dictionary<string, object>();
                    foreach (var kv in pars)
                    {
                        var p = U.FindParam(s, kv.Key, null);
                        if (p == null) { errs.Add($"sem parâmetro '{kv.Key}' na folha (se for do carimbo, ele precisa estar na folha)"); continue; }
                        if (p.IsReadOnly) { errs.Add($"'{kv.Key}' é somente leitura"); continue; }
                        string before = U.Display(p);
                        if (!U.SetValue(p, kv.Value)) errs.Add($"valor recusado em '{kv.Key}'");
                        changed[kv.Key] = new { before, after = U.Display(p) };
                    }
                    res.Add(new
                    {
                        id = s.Id.Value,
                        number = n0 == s.SheetNumber ? n0 : $"{n0} → {s.SheetNumber}",
                        name = m0 == s.Name ? m0 : $"{m0} → {s.Name}",
                        @params = changed.Count > 0 ? changed : null,
                        errors = errs.Count > 0 ? errs : null
                    });
                }
                return res;
            });
            return new { dry_run = dry, nada_foi_alterado = rolled, sheets = rows, warnings };
        }

        // ================= tabelas =================

        private static object ReadSchedule(Document doc, JsonElement a)
        {
            ViewSchedule vs;
            if (U.OptId(a, "schedule_id") is long id) vs = U.Get(doc, id) as ViewSchedule;
            else
            {
                string name = U.Str(a, "name") ?? throw new ArgumentException("Informe schedule_id ou name.");
                var all = new FilteredElementCollector(doc).OfClass(typeof(ViewSchedule)).Cast<ViewSchedule>().Where(v => !v.IsTemplate).ToList();
                vs = all.FirstOrDefault(v => string.Equals(v.Name, name, StringComparison.OrdinalIgnoreCase))
                    ?? all.FirstOrDefault(v => v.Name.IndexOf(name, StringComparison.OrdinalIgnoreCase) >= 0);
            }
            if (vs == null) throw new ArgumentException("Tabela não encontrada (use list_views com view_type=Schedule).");

            var body = vs.GetTableData().GetSectionData(SectionType.Body);
            var header = vs.GetTableData().GetSectionData(SectionType.Header);
            int maxRows = (int)U.Num(a, "limit", 500);
            var rows = new List<List<string>>();
            for (int r = body.FirstRowNumber; r <= body.LastRowNumber && rows.Count < maxRows; r++)
            {
                var row = new List<string>();
                for (int c = body.FirstColumnNumber; c <= body.LastColumnNumber; c++) row.Add(vs.GetCellText(SectionType.Body, r, c));
                rows.Add(row);
            }

            string csv = U.Str(a, "csv_path");
            if (csv != null)
            {
                csv = Environment.ExpandEnvironmentVariables(csv);
                var dir = Path.GetDirectoryName(Path.GetFullPath(csv));
                Directory.CreateDirectory(dir);
                var opt = new ViewScheduleExportOptions { FieldDelimiter = ";", Title = false };
                vs.Export(dir, Path.GetFileName(csv), opt);
            }
            return new
            {
                id = vs.Id.Value,
                name = vs.Name,
                title = header.NumberOfRows > 0 ? vs.GetCellText(SectionType.Header, header.FirstRowNumber, header.FirstColumnNumber) : null,
                rows_total = body.NumberOfRows,
                columns = body.NumberOfColumns,
                csv_saved = csv,
                rows
            };
        }

        // ================= exportações =================

        private static string Folder(JsonElement a)
        {
            string f = U.Str(a, "folder") ?? throw new ArgumentException("Informe 'folder' (pasta de saída no Windows).");
            f = Environment.ExpandEnvironmentVariables(f);
            Directory.CreateDirectory(f);
            return f;
        }

        private static string SafeName(string n)
        {
            foreach (var ch in Path.GetInvalidFileNameChars()) n = n.Replace(ch, '_');
            return n.Trim();
        }

        /// <summary>Lista de folhas/vistas + nome de arquivo de cada uma (names[] na mesma ordem, ou nome automático).</summary>
        private static List<(View v, string file)> Targets(Document doc, JsonElement a, string ext)
        {
            var ids = U.Ids(a, "view_ids", false) ?? U.Ids(a, "sheet_ids");
            var names = U.StrList(a, "file_names");
            var list = new List<(View, string)>();
            for (int i = 0; i < ids.Count; i++)
            {
                var v = doc.GetElement(ids[i]) as View ?? throw new ArgumentException($"{ids[i].Value} não é folha/vista.");
                string auto = v is ViewSheet s ? $"{s.SheetNumber} - {s.Name}" : v.Name;
                string file = i < names.Count && !string.IsNullOrWhiteSpace(names[i]) ? names[i] : auto;
                if (file.EndsWith("." + ext, StringComparison.OrdinalIgnoreCase)) file = file.Substring(0, file.Length - ext.Length - 1);
                list.Add((v, SafeName(file)));
            }
            return list;
        }

        private static object Plan(string folder, List<(View v, string file)> t, string ext) => t.Select(x =>
        {
            string full = Path.Combine(folder, x.file + "." + ext);
            return new
            {
                id = x.v.Id.Value,
                view = x.v is ViewSheet s ? $"{s.SheetNumber} - {s.Name}" : x.v.Name,
                file = full,
                exists = File.Exists(full) ? true : (bool?)null,
                path_too_long = full.Length > 230 ? true : (bool?)null
            };
        }).ToList();

        private static object ExportPdf(Document doc, JsonElement a)
        {
            string folder = Folder(a);
            var targets = Targets(doc, a, "pdf");
            bool combine = U.Bool(a, "combine");
            PDFExportOptions opt;
            string setup = U.Str(a, "setup_name");
            if (setup != null)
                opt = ExportPDFSettings.FindByName(doc, setup)?.GetOptions()
                    ?? throw new ArgumentException($"Configuração PDF '{setup}' não encontrada (use list_export_setups).");
            else
            {
                opt = new PDFExportOptions
                {
                    PaperFormat = ExportPaperFormat.Default,
                    ZoomType = ZoomType.Zoom,
                    ZoomPercentage = 100,
                    HideCropBoundaries = true,
                    HideScopeBoxes = true,
                    HideReferencePlane = true,
                    HideUnreferencedViewTags = true,
                    MaskCoincidentLines = true,
                    StopOnError = false
                };
                string color = (U.Str(a, "color", "color") ?? "color").ToLowerInvariant();
                opt.ColorDepth = color switch { "gray" or "grayscale" or "cinza" => ColorDepthType.GrayScale, "bw" or "black" or "preto" => ColorDepthType.BlackLine, _ => ColorDepthType.Color };
            }

            if (combine)
            {
                string name = SafeName(U.Str(a, "combined_name") ?? doc.Title);
                if (U.Bool(a, "dry_run")) return new { dry_run = true, file = Path.Combine(folder, name + ".pdf"), sheets = targets.Count };
                opt.Combine = true;
                opt.FileName = name;
                bool ok = doc.Export(folder, targets.Select(x => x.v.Id).ToList(), opt);
                return new { exported = ok, file = Path.Combine(folder, name + ".pdf"), sheets = targets.Count };
            }

            if (U.Bool(a, "dry_run")) return new { dry_run = true, nada_foi_exportado = true, folder, files = Plan(folder, targets, "pdf") };
            var res = new List<object>();
            int okCount = 0;
            foreach (var (v, file) in targets)
            {
                opt.Combine = true; // uma folha por chamada: o FileName vale exatamente
                opt.FileName = file;
                bool ok;
                string err = null;
                try { ok = doc.Export(folder, new List<ElementId> { v.Id }, opt); }
                catch (Exception ex) { ok = false; err = ex.Message; }
                if (ok) okCount++;
                res.Add(new { id = v.Id.Value, file = Path.Combine(folder, file + ".pdf"), ok, error = err });
            }
            return new { folder, exported = okCount, results = res };
        }

        private static object ExportDwg(Document doc, JsonElement a)
        {
            string folder = Folder(a);
            var targets = Targets(doc, a, "dwg");
            string setup = U.Str(a, "setup_name");
            DWGExportOptions opt = setup != null
                ? DWGExportOptions.GetPredefinedOptions(doc, setup) ?? throw new ArgumentException($"Configuração DWG '{setup}' não encontrada (use list_export_setups).")
                : new DWGExportOptions();
            opt.MergedViews = !U.Bool(a, "xrefs", false); // padrão: um DWG único por folha, sem referências externas
            string ver = U.Str(a, "acad_version");
            if (ver != null && Enum.TryParse<ACADVersion>(ver, true, out var av)) opt.FileVersion = av;

            if (U.Bool(a, "dry_run"))
                return new { dry_run = true, nada_foi_exportado = true, folder, setup = setup ?? "(padrão do Revit)", merged_views = opt.MergedViews, files = Plan(folder, targets, "dwg") };

            var res = new List<object>();
            int okCount = 0;
            foreach (var (v, file) in targets)
            {
                bool ok;
                string err = null;
                try { ok = doc.Export(folder, file, new List<ElementId> { v.Id }, opt); }
                catch (Exception ex) { ok = false; err = ex.Message; }
                if (ok) okCount++;
                res.Add(new { id = v.Id.Value, file = Path.Combine(folder, file + ".dwg"), ok, error = err });
            }
            return new { folder, exported = okCount, results = res };
        }

        private static object Setups(Document doc) => new
        {
            dwg = BaseExportOptions.GetPredefinedSetupNames(doc).ToList(),
            pdf = new FilteredElementCollector(doc).OfClass(typeof(ExportPDFSettings)).Select(s => s.Name).ToList()
        };

        // ================= IFC =================

        private static readonly Dictionary<string, string> VisusOptions = new Dictionary<string, string>
        {
            // checklist AltoQi Visus (Revit 2023+)
            ["ExportInternalRevitPropertySets"] = "true",
            ["ExportIFCCommonPropertySets"] = "true",
            ["ExportSchedulesAsPsets"] = "true",
            ["ExportSpecificSchedules"] = "false",
            ["ExportPartsAsBuildingElements"] = "true",
            ["UseActiveViewGeometry"] = "true",
            ["UseFamilyAndTypeNameForReference"] = "true",
            ["IncludeSiteElevation"] = "true",
            ["StoreIFCGUID"] = "true",
            ["VisibleElementsOfCurrentView"] = "true",
            ["IncludeSteelElements"] = "true",
            ["TessellationLevelOfDetail"] = "0.25", // Extra baixo
            ["SitePlacement"] = "0",                // Coordenadas compartilhadas
            ["ExportBoundingBox"] = "false",
            ["ExportRoomsInView"] = "false",
            ["SpaceBoundaries"] = "0",
        };

        private static object ExportIfc(UIDocument uidoc, JsonElement a)
        {
            var doc = uidoc.Document;
            string purpose = (U.Str(a, "purpose") ?? throw new ArgumentException("Informe 'purpose' (finalidade): 'visus' ou 'custom'. Pergunte ao usuário antes.")).ToLowerInvariant();
            View view = U.OptId(a, "view_id") is long vid ? U.Get(doc, vid) as View : doc.ActiveView;
            if (view == null) throw new ArgumentException("Vista não encontrada.");

            // ---------- conferências ----------
            var checks = new List<string>();
            var problems = new List<string>();
            var v3 = view as View3D;
            if (v3 == null || view.IsTemplate) problems.Add($"A vista '{view.Name}' não é uma vista 3D. Para o Visus, use uma vista 3D com tudo que vai pro orçamento visível.");
            else
            {
                checks.Add($"Vista 3D: {view.Name}");
                if (v3.IsSectionBoxActive) problems.Add("A caixa de corte está ATIVA nessa vista: o que estiver fora dela não vai pro IFC.");
            }
            if (view.IsTemporaryHideIsolateActive()) problems.Add("Ocultar/isolar temporário está ativo nessa vista.");

            var units = doc.GetUnits();
            string Unit(ForgeTypeId spec) { try { return LabelUtils.GetLabelForUnit(units.GetFormatOptions(spec).GetUnitTypeId()); } catch { return "?"; } }
            string uLen = Unit(SpecTypeId.Length), uArea = Unit(SpecTypeId.Area), uVol = Unit(SpecTypeId.Volume);
            checks.Add($"Unidades: comprimento {uLen}, área {uArea}, volume {uVol}");
            if (purpose == "visus")
            {
                bool meters(ForgeTypeId spec) { var id = units.GetFormatOptions(spec).GetUnitTypeId(); return id == UnitTypeId.Meters || id == UnitTypeId.SquareMeters || id == UnitTypeId.CubicMeters || id == UnitTypeId.MetersCentimeters; }
                if (!meters(SpecTypeId.Length) || !meters(SpecTypeId.Area) || !meters(SpecTypeId.Volume))
                    problems.Add("Checklist Visus: comprimento, área e volume precisam estar em metros (UN). Hoje: " + $"{uLen} / {uArea} / {uVol}.");
            }

            var links = new FilteredElementCollector(doc).OfClass(typeof(RevitLinkInstance)).ToElements();
            var linksVisible = links.Where(l => !l.IsHidden(view)).ToList();
            if (linksVisible.Count > 0 && !view.GetCategoryHidden(new ElementId(BuiltInCategory.OST_RvtLinks)))
                problems.Add($"Há {linksVisible.Count} vínculo(s) RVT visível(is) na vista. Checklist: não exportar vínculos junto (oculte a categoria Vínculos RVT na vista).");

            var hiddenCats = new List<string>();
            foreach (Category c in doc.Settings.Categories)
                if (c.CategoryType == CategoryType.Model && c.get_AllowsVisibilityControl(view) && view.GetCategoryHidden(c.Id))
                    hiddenCats.Add(c.Name);
            var hiddenEls = new FilteredElementCollector(doc).WhereElementIsNotElementType()
                .Where(e => e.Category != null && e.Category.CategoryType == CategoryType.Model && e.CanBeHidden(view) && e.IsHidden(view))
                .ToList();
            var filters = view.GetFilters().Where(f => !view.GetFilterVisibility(f)).Select(f => doc.GetElement(f)?.Name).ToList();

            // ---------- opções ----------
            var opt = new IFCExportOptions
            {
                FileVersion = IFCVersion.IFC2x3CV2,
                WallAndColumnSplitting = true,
                ExportBaseQuantities = true,
                FilterViewId = view.Id,
                SpaceBoundaryLevel = 0
            };
            var applied = new Dictionary<string, string>();
            if (purpose == "visus") foreach (var kv in VisusOptions) applied[kv.Key] = kv.Value;
            if (U.Has(a, "options"))
                foreach (var p in a.GetProperty("options").EnumerateObject())
                {
                    string val = p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() : p.Value.ToString().ToLowerInvariant();
                    switch (p.Name)
                    {
                        case "FileVersion": opt.FileVersion = Enum.Parse<IFCVersion>(val, true); break;
                        case "WallAndColumnSplitting": opt.WallAndColumnSplitting = bool.Parse(val); break;
                        case "ExportBaseQuantities": opt.ExportBaseQuantities = bool.Parse(val); break;
                        case "SpaceBoundaryLevel": opt.SpaceBoundaryLevel = int.Parse(val); break;
                        case "FamilyMappingFile": opt.FamilyMappingFile = val; break;
                        default: applied[p.Name] = val; break;
                    }
                }
            foreach (var kv in applied) opt.AddOption(kv.Key, kv.Value);

            string folder = Folder(a);
            string file = SafeName(U.Str(a, "file_name") ?? doc.Title);
            if (file.EndsWith(".ifc", StringComparison.OrdinalIgnoreCase)) file = file.Substring(0, file.Length - 4);
            string full = Path.Combine(folder, file + ".ifc");

            var report = new
            {
                purpose,
                view = view.Name,
                file = full,
                file_exists = File.Exists(full),
                ifc_version = opt.FileVersion.ToString(),
                split_by_level = opt.WallAndColumnSplitting,
                base_quantities = opt.ExportBaseQuantities,
                options = applied,
                checks,
                problems,
                hidden_categories_in_view = hiddenCats,
                hidden_elements_in_view = hiddenEls.Count,
                hidden_element_ids = U.JoinIds(hiddenEls.Take(300).Select(e => e.Id)),
                filters_hiding = filters,
                note = "Elementos ocultos/filtrados NÃO vão pro IFC (só o visível na vista). Confirme com o usuário se algum deles deveria ir pro orçamento."
            };
            if (U.Bool(a, "dry_run")) return new { dry_run = true, nada_foi_exportado = true, report };
            if (problems.Count > 0 && !U.Bool(a, "ignore_problems"))
                throw new InvalidOperationException("Exportação não feita. Corrija ou confirme com o usuário (ignore_problems=true): " + string.Join(" | ", problems));

            // A exportação IFC precisa de transação (grava o IFC GUID nos elementos quando StoreIFCGUID=true).
            var pre = new SilentFailures();
            bool ok;
            using (var t = new Transaction(doc, "Claude MCP: exportar IFC"))
            {
                U.ApplySilent(t, pre);
                t.Start();
                ok = doc.Export(folder, file, opt);
                if (applied.TryGetValue("StoreIFCGUID", out var sg) && sg == "true") t.Commit(); else t.RollBack();
            }
            return new
            {
                exported = ok && File.Exists(full),
                file = full,
                size_mb = File.Exists(full) ? Math.Round(new FileInfo(full).Length / 1048576.0, 2) : 0,
                warnings = pre.Warnings.Distinct().Take(20).ToList(),
                report
            };
        }
    }
}
