using System.Globalization;
using System.Text;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>Grupos, busca filtrada, alteração em lote, quantitativo e auditoria. Unidades SI.</summary>
    internal static class ModelTools
    {
        private static readonly HashSet<string> Names = new HashSet<string>
        { "group_info", "find_elements", "set_parameter_bulk", "quantitativo", "audit_model" };
        public static bool Handles(string tool) => Names.Contains(tool);

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            var uidoc = app.ActiveUIDocument ?? throw new InvalidOperationException("Nenhum modelo aberto no Revit.");
            var doc = uidoc.Document;
            switch (tool)
            {
                case "group_info": return GroupInfo(uidoc, a);
                case "find_elements": return Find(uidoc, a);
                case "set_parameter_bulk": return SetBulk(doc, a);
                case "quantitativo": return Quantities(uidoc, a);
                case "audit_model": return Audit(doc, a);
                default: throw new ArgumentException(tool);
            }
        }

        // ================= group_info =================

        private static object GroupInfo(UIDocument uidoc, JsonElement a)
        {
            var doc = uidoc.Document;
            int limit = (int)U.Num(a, "limit", 300);

            if (U.Bool(a, "list_all"))
            {
                var types = new FilteredElementCollector(doc).OfClass(typeof(GroupType)).Cast<GroupType>().ToList();
                return types.Select(gt =>
                {
                    var inst = gt.Groups.Cast<Group>().ToList();
                    return new
                    {
                        type_id = gt.Id.Value,
                        name = gt.Name,
                        kind = gt.Category?.Name,
                        instances = inst.Count,
                        instance_ids = U.JoinIds(inst.Select(g => g.Id)),
                        nested_in = inst.Where(g => g.GroupId != ElementId.InvalidElementId)
                            .Select(g => doc.GetElement(g.GroupId)?.Name).Distinct().ToList()
                    };
                }).OrderByDescending(x => x.instances).ToList();
            }

            Element e = U.OptId(a, "element_id") is long id ? U.Get(doc, id)
                : uidoc.Selection.GetElementIds().Select(doc.GetElement).FirstOrDefault()
                ?? throw new ArgumentException("Informe element_id (grupo ou um membro) ou selecione um grupo no Revit. Use list_all=true para listar todos os grupos.");

            string memberNote = null;
            Group g = e as Group;
            if (g == null)
            {
                if (e.GroupId == ElementId.InvalidElementId)
                    return new { element = U.Summary(doc, e), in_group = false, note = "Esse elemento não pertence a nenhum grupo." };
                g = (Group)doc.GetElement(e.GroupId);
                memberNote = $"O elemento {e.Id.Value} é membro do grupo '{g.Name}' (id {g.Id.Value}).";
            }

            var members = g.GetMemberIds().Select(doc.GetElement).Where(x => x != null).ToList();
            var siblings = g.GroupType.Groups.Cast<Group>().ToList();
            var counts = siblings.Select(s => new
            {
                id = s.Id.Value,
                origin = U.Arr((s.Location as LocationPoint)?.Point ?? XYZ.Zero),
                level = U.LevelName(doc, s),
                members = s.GetMemberIds().Count,
                pinned = s.Pinned,
                parent_group = s.GroupId != ElementId.InvalidElementId ? doc.GetElement(s.GroupId)?.Name : null
            }).ToList();
            int max = counts.Max(c => c.members);

            var nested = members.OfType<Group>().Select(n => new
            {
                id = n.Id.Value, name = n.Name, kind = n.Category?.Name, members = n.GetMemberIds().Count
            }).ToList();

            return new
            {
                note = memberNote,
                group = new
                {
                    id = g.Id.Value, name = g.Name, type_id = g.GroupType.Id.Value, kind = g.Category?.Name,
                    level = U.LevelName(doc, g), pinned = g.Pinned,
                    parent_group = g.GroupId != ElementId.InvalidElementId ? doc.GetElement(g.GroupId)?.Name : null,
                    attached_detail_groups = g.GetAvailableAttachedDetailGroupTypeIds().Count
                },
                members_total = members.Count,
                members_by_category = members.GroupBy(m => m.Category?.Name ?? "(sem categoria)")
                    .Select(x => new { category = x.Key, count = x.Count() }).OrderByDescending(x => x.count).ToList(),
                nested_groups = nested,
                pinned_members = U.JoinIds(members.Where(m => m.Pinned).Select(m => m.Id)),
                instances = counts,
                possible_excluded = counts.Where(c => c.members < max)
                    .Select(c => new { instance_id = c.id, missing_members = max - c.members }).ToList(),
                excluded_note = "A API do Revit não lista membros excluídos diretamente. 'possible_excluded' compara a contagem de membros entre as instâncias do mesmo tipo: a que tem menos membros provavelmente tem elemento excluído.",
                members_list = members.Take(limit).Select(m => U.Summary(doc, m)).ToList(),
                members_ids = U.JoinIds(members.Select(m => m.Id))
            };
        }

        // ================= find_elements =================

        private class Cond { public string Param, Builtin, Op, Value; }

        private static List<Cond> Conds(JsonElement a)
        {
            var list = new List<Cond>();
            if (!U.Has(a, "where")) return list;
            foreach (var w in a.GetProperty("where").EnumerateArray())
                list.Add(new Cond
                {
                    Param = U.Str(w, "parameter"),
                    Builtin = U.Str(w, "builtin"),
                    Op = (U.Str(w, "op", "equals") ?? "equals").ToLowerInvariant(),
                    Value = U.Str(w, "value")
                });
            return list;
        }

        private static bool Match(Document doc, Element e, Cond c)
        {
            var p = U.FindParamInstOrType(doc, e, c.Param, c.Builtin);
            string text = U.Display(p);
            double? num = U.Number(p);
            double cmp = 0;
            bool isNum = c.Value != null && double.TryParse(c.Value.Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out cmp);
            switch (c.Op)
            {
                case "exists": return p != null;
                case "empty": return p == null || string.IsNullOrWhiteSpace(text);
                case "not_empty": return !string.IsNullOrWhiteSpace(text);
                case "contains": return text != null && text.IndexOf(c.Value ?? "", StringComparison.OrdinalIgnoreCase) >= 0;
                case "not_contains": return text == null || text.IndexOf(c.Value ?? "", StringComparison.OrdinalIgnoreCase) < 0;
                case "starts_with": return text != null && text.StartsWith(c.Value ?? "", StringComparison.OrdinalIgnoreCase);
                case "gt": return isNum && num.HasValue && num.Value > cmp + 1e-9;
                case "gte": return isNum && num.HasValue && num.Value >= cmp - 1e-9;
                case "lt": return isNum && num.HasValue && num.Value < cmp - 1e-9;
                case "lte": return isNum && num.HasValue && num.Value <= cmp + 1e-9;
                case "not_equals":
                    if (isNum && num.HasValue) return Math.Abs(num.Value - cmp) > 1e-4;
                    return !string.Equals(text, c.Value, StringComparison.OrdinalIgnoreCase);
                default: // equals
                    if (isNum && num.HasValue) return Math.Abs(num.Value - cmp) <= 1e-4;
                    return string.Equals(text, c.Value, StringComparison.OrdinalIgnoreCase);
            }
        }

        /// <summary>Coleta elementos com os filtros comuns (category, categories, type/family contém, nível, grupo, vista, seleção, where).</summary>
        internal static List<Element> Collect(UIDocument uidoc, JsonElement a)
        {
            var doc = uidoc.Document;
            IEnumerable<Element> items;
            if (U.Bool(a, "selection_only"))
                items = uidoc.Selection.GetElementIds().Select(doc.GetElement).Where(x => x != null);
            else
            {
                var col = U.Bool(a, "active_view_only") ? new FilteredElementCollector(doc, doc.ActiveView.Id) : new FilteredElementCollector(doc);
                var cats = U.StrList(a, "categories");
                if (U.Str(a, "category") != null) cats.Add(U.Str(a, "category"));
                if (cats.Count == 1) col = col.OfCategoryId(U.ResolveCategory(doc, cats[0]));
                else if (cats.Count > 1)
                    col = col.WherePasses(new ElementMulticategoryFilter(cats.Select(c => U.ResolveCategory(doc, c)).ToList()));
                else
                    throw new ArgumentException("Informe category (ou categories), ou selection_only=true.");
                items = col.WhereElementIsNotElementType().ToElements();
            }

            string typeHas = U.Str(a, "type_contains"), famHas = U.Str(a, "family_contains"), lvlHas = U.Str(a, "level"), lvlEq = U.Str(a, "level_equals");
            string inGroup = (U.Str(a, "in_group", "any") ?? "any").ToLowerInvariant();
            var conds = Conds(a);

            return items.Where(e =>
            {
                if (typeHas != null && (U.TypeName(doc, e) ?? "").IndexOf(typeHas, StringComparison.OrdinalIgnoreCase) < 0) return false;
                if (famHas != null && (U.FamilyName(doc, e) ?? "").IndexOf(famHas, StringComparison.OrdinalIgnoreCase) < 0) return false;
                if (lvlHas != null || lvlEq != null)
                {
                    string ln = U.LevelName(doc, e) ?? "";
                    if (lvlEq != null && !string.Equals(ln, lvlEq, StringComparison.OrdinalIgnoreCase)) return false;
                    if (lvlHas != null && ln.IndexOf(lvlHas, StringComparison.OrdinalIgnoreCase) < 0) return false;
                }
                bool grouped = e.GroupId != ElementId.InvalidElementId;
                if (inGroup == "true" || inGroup == "yes") { if (!grouped) return false; }
                else if (inGroup == "false" || inGroup == "no") { if (grouped) return false; }
                return conds.All(c => Match(doc, e, c));
            }).ToList();
        }

        private static object Find(UIDocument uidoc, JsonElement a)
        {
            var doc = uidoc.Document;
            var found = Collect(uidoc, a);
            int limit = (int)U.Num(a, "limit", 200);
            var fields = U.StrList(a, "fields");
            string groupBy = U.Str(a, "group_by");

            object rows = null;
            if (!U.Bool(a, "ids_only"))
                rows = found.Take(limit).Select(e =>
                {
                    var d = new Dictionary<string, object>
                    {
                        ["id"] = e.Id.Value, ["category"] = e.Category?.Name, ["family"] = U.FamilyName(doc, e),
                        ["type"] = U.TypeName(doc, e), ["level"] = U.LevelName(doc, e)
                    };
                    if (e.GroupId != ElementId.InvalidElementId) d["group"] = doc.GetElement(e.GroupId)?.Name;
                    if (e.Pinned) d["pinned"] = true;
                    foreach (var f in fields) d[f] = U.Display(U.FindParamInstOrType(doc, e, f, null));
                    return d;
                }).ToList();

            object summary = null;
            if (groupBy != null)
            {
                Func<Element, string> key = groupBy.ToLowerInvariant() switch
                {
                    "type" => e => $"{U.FamilyName(doc, e)} : {U.TypeName(doc, e)}",
                    "level" => e => U.LevelName(doc, e) ?? "(sem nível)",
                    "category" => e => e.Category?.Name ?? "(sem categoria)",
                    "group" => e => e.GroupId != ElementId.InvalidElementId ? doc.GetElement(e.GroupId)?.Name : "(fora de grupo)",
                    _ => e => U.Display(U.FindParamInstOrType(doc, e, groupBy, null)) ?? "(vazio)"
                };
                summary = found.GroupBy(key).Select(x => new { key = x.Key, count = x.Count(), ids = U.JoinIds(x.Select(e => e.Id)) })
                    .OrderBy(x => x.key).ToList();
            }

            return new
            {
                total = found.Count,
                returned = rows == null ? 0 : Math.Min(found.Count, limit),
                ids_for_select_by_id = U.JoinIds(found.Select(e => e.Id)),
                summary,
                elements = rows
            };
        }

        // ================= set_parameter_bulk =================

        private static object SetBulk(Document doc, JsonElement a)
        {
            var ids = U.Ids(a, "element_ids");
            string name = U.Str(a, "parameter"), builtin = U.Str(a, "builtin");
            string value = U.Str(a, "value") ?? throw new ArgumentException("Informe 'value'.");
            if (name == null && builtin == null) throw new ArgumentException("Informe 'parameter' (nome) ou 'builtin'.");
            bool onType = U.Bool(a, "on_type"), dry = U.Bool(a, "dry_run");

            var targets = ids.Select(doc.GetElement).Where(e => e != null)
                .Select(e => onType ? doc.GetElement(e.GetTypeId()) ?? e : e)
                .GroupBy(e => e.Id).Select(x => x.First()).ToList();

            var skipped = new List<object>();
            var changes = new List<(Element e, Parameter p, string before)>();
            foreach (var e in targets)
            {
                var p = U.FindParam(e, name, builtin);
                if (p == null) { skipped.Add(new { id = e.Id.Value, reason = "não tem o parâmetro" }); continue; }
                if (p.IsReadOnly) { skipped.Add(new { id = e.Id.Value, reason = "somente leitura" }); continue; }
                changes.Add((e, p, U.Display(p)));
            }
            int inGroups = changes.Count(c => c.e.GroupId != ElementId.InvalidElementId);

            var (rows, warnings, rolled) = U.SafeTxn(doc, $"{name ?? builtin} em lote", dry, () =>
            {
                var res = new List<BulkRow>();
                foreach (var (e, p, before) in changes)
                {
                    bool ok = U.SetValue(p, value);
                    res.Add(new BulkRow { id = e.Id.Value, before = before, after = ok ? U.Display(p) : null, ok = ok });
                }
                return res;
            });

            return new
            {
                dry_run = dry,
                nada_foi_alterado = rolled,
                parameter = name ?? builtin,
                value,
                to_change = changes.Count,
                failed = rows.Count(r => !r.ok),
                skipped,
                members_of_groups = inGroups,
                group_note = inGroups > 0 ? "Alguns elementos estão em grupos. Se o Revit exigir 'Editar grupo', a operação inteira é desfeita e o motivo aparece no erro." : null,
                warnings = warnings.Distinct().Take(30).ToList(),
                results = rows.Take((int)U.Num(a, "limit", 100)).ToList()
            };
        }

        private class BulkRow { public long id { get; set; } public string before { get; set; } public string after { get; set; } public bool ok { get; set; } }

        // ================= quantitativo =================

        private static double P(Element e, BuiltInParameter bip)
        {
            var p = e.get_Parameter(bip);
            return p != null && p.HasValue && p.StorageType == StorageType.Double ? p.AsDouble() : 0;
        }

        private static object Quantities(UIDocument uidoc, JsonElement a)
        {
            var doc = uidoc.Document;
            var els = Collect(uidoc, a);
            string by = (U.Str(a, "group_by", "type") ?? "type").ToLowerInvariant();
            bool byLevel = by.Contains("level");
            bool byMaterial = by.Contains("material");

            var rows = new Dictionary<string, double[]>(); // count, area, volume, length
            var keyParts = new Dictionary<string, string[]>();
            void Add(string type, string lvl, double cnt, double area, double vol, double len)
            {
                string k = byLevel ? type + "\u0001" + lvl : type;
                if (!rows.TryGetValue(k, out var r)) { r = new double[4]; rows[k] = r; keyParts[k] = new[] { type, lvl }; }
                r[0] += cnt; r[1] += area; r[2] += vol; r[3] += len;
            }

            foreach (var e in els)
            {
                string lvl = U.LevelName(doc, e) ?? "(sem nível)";
                if (byMaterial)
                {
                    var mats = e.GetMaterialIds(false);
                    foreach (var mid in mats)
                        Add(doc.GetElement(mid)?.Name ?? "(material)", lvl, 1, e.GetMaterialArea(mid, false), e.GetMaterialVolume(mid), 0);
                    foreach (var mid in e.GetMaterialIds(true))
                        Add((doc.GetElement(mid)?.Name ?? "(material)") + " [pintura]", lvl, 1, e.GetMaterialArea(mid, true), 0, 0);
                }
                else
                {
                    string type = by.StartsWith("category") ? (e.Category?.Name ?? "?") : $"{e.Category?.Name} | {U.FamilyName(doc, e)} : {U.TypeName(doc, e)}";
                    double area = P(e, BuiltInParameter.HOST_AREA_COMPUTED);
                    double vol = P(e, BuiltInParameter.HOST_VOLUME_COMPUTED);
                    double len = e is Wall ? P(e, BuiltInParameter.CURVE_ELEM_LENGTH)
                        : (e.Location is LocationCurve lc ? lc.Curve.Length : 0);
                    if (e is Room rm) area = rm.Area;
                    Add(type, lvl, 1, area, vol, len);
                }
            }

            var list = rows.Select(kv => new Dictionary<string, object>
            {
                [byMaterial ? "material" : "type"] = keyParts[kv.Key][0],
                ["level"] = byLevel ? keyParts[kv.Key][1] : null,
                ["count"] = (int)kv.Value[0],
                ["area_m2"] = U.M2(kv.Value[1]),
                ["volume_m3"] = U.M3(kv.Value[2]),
                ["length_m"] = U.M(kv.Value[3])
            }).OrderBy(d => (string)d[byMaterial ? "material" : "type"]).ThenBy(d => d["level"] as string).ToList();

            string csv = U.Str(a, "csv_path");
            if (csv != null)
            {
                csv = Environment.ExpandEnvironmentVariables(csv);
                Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(csv)));
                var sb = new StringBuilder();
                sb.AppendLine((byMaterial ? "Material" : "Tipo") + ";Nível;Qtd;Área (m²);Volume (m³);Comprimento (m)");
                foreach (var d in list)
                    sb.AppendLine(string.Join(";", d.Values.Select(v => v is double dv ? dv.ToString("0.####", new CultureInfo("pt-BR")) : v?.ToString())));
                File.WriteAllText(csv, sb.ToString(), new UTF8Encoding(true));
            }

            return new
            {
                elements = els.Count,
                group_by = by,
                note = "Área/volume são os calculados pelo Revit (líquidos, descontando aberturas). Paredes: comprimento = 'Comprimento'. Por material: área/volume de cada camada/material; [pintura] = material aplicado com Pintar.",
                csv_saved = csv,
                rows = list
            };
        }

        // ================= audit_model =================

        private static object Audit(Document doc, JsonElement a)
        {
            int top = (int)U.Num(a, "limit", 25);
            var warnings = doc.GetWarnings();
            var byText = warnings.GroupBy(w => w.GetDescriptionText()).Select(g => new
            {
                warning = g.Key,
                count = g.Count(),
                example_ids = U.JoinIds(g.Take(10).SelectMany(w => w.GetFailingElements()).Distinct().Take(20))
            }).OrderByDescending(x => x.count).Take(top).ToList();

            var usedTypes = new HashSet<long>(new FilteredElementCollector(doc).WhereElementIsNotElementType()
                .Select(e => e.GetTypeId().Value));
            var unusedSymbols = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>()
                .Where(s => !usedTypes.Contains(s.Id.Value)).ToList();

            var inPlace = new FilteredElementCollector(doc).OfClass(typeof(FamilyInstance)).Cast<FamilyInstance>()
                .Where(fi => fi.Symbol?.Family?.IsInPlace == true).ToList();
            var imports = new FilteredElementCollector(doc).OfClass(typeof(ImportInstance)).Cast<ImportInstance>().ToList();
            var links = new FilteredElementCollector(doc).OfClass(typeof(RevitLinkInstance)).Cast<RevitLinkInstance>().ToList();
            var rooms = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_Rooms).Cast<SpatialElement>().ToList();
            var views = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>()
                .Where(v => !v.IsTemplate && v.ViewType != ViewType.DrawingSheet && v.ViewType != ViewType.ProjectBrowser
                    && v.ViewType != ViewType.SystemBrowser && v.ViewType != ViewType.Internal && v.ViewType != ViewType.Undefined).ToList();
            var onSheets = new HashSet<long>(new FilteredElementCollector(doc).OfClass(typeof(Viewport)).Cast<Viewport>().Select(vp => vp.ViewId.Value));
            var schedulesOnSheets = new HashSet<long>(new FilteredElementCollector(doc).OfClass(typeof(ScheduleSheetInstance)).Cast<ScheduleSheetInstance>().Select(s => s.ScheduleId.Value));

            // elementos por nível nas categorias pedidas (ajuda a achar N.A. x N.O. trocado)
            object perLevel = null;
            var cats = U.StrList(a, "level_check_categories");
            if (cats.Count > 0)
            {
                perLevel = cats.Select(c =>
                {
                    var els = new FilteredElementCollector(doc).OfCategoryId(U.ResolveCategory(doc, c)).WhereElementIsNotElementType().ToElements();
                    return new
                    {
                        category = c,
                        by_level = els.GroupBy(e => U.LevelName(doc, e) ?? "(sem nível)")
                            .Select(g => new { level = g.Key, count = g.Count(), ids = g.Count() <= 60 ? U.JoinIds(g.Select(e => e.Id)) : "(muitos — use find_elements)" })
                            .OrderBy(x => x.level).ToList()
                    };
                }).ToList();
            }

            return new
            {
                model = doc.Title,
                warnings_total = warnings.Count,
                warnings_top = byText,
                unused_family_types = unusedSymbols.Count,
                unused_examples = unusedSymbols.Take(top).Select(s => $"{s.FamilyName} : {s.Name}").ToList(),
                in_place_families = inPlace.Count,
                cad_imports = imports.Select(i => new { id = i.Id.Value, name = i.Category?.Name, linked = i.IsLinked, view_specific = i.ViewSpecific }).Take(top).ToList(),
                revit_links = links.Select(l => new { id = l.Id.Value, name = l.Name }).ToList(),
                rooms_not_placed = rooms.Count(r => r.Location == null),
                rooms_not_enclosed = rooms.Count(r => r.Location != null && r.Area <= 0),
                views_total = views.Count,
                views_not_on_sheets = views.Count(v => v.ViewType != ViewType.Schedule && !onSheets.Contains(v.Id.Value)),
                schedules_not_on_sheets = views.Count(v => v.ViewType == ViewType.Schedule && !schedulesOnSheets.Contains(v.Id.Value)),
                model_groups = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_IOSModelGroups).WhereElementIsNotElementType().GetElementCount(),
                elements_per_level = perLevel,
                hint = "Para ver elementos de um aviso, use select_elements com os example_ids. Para conferir nível errado (ex.: N.A. no lugar de N.O.), passe level_check_categories."
            };
        }
    }
}
