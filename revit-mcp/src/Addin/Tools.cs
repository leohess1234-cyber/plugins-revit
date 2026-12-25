using System.Globalization;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Ferramentas expostas ao Claude. Tudo roda na thread do Revit.
    /// Unidades de entrada/saída: METROS e GRAUS.
    /// </summary>
    internal static class Tools
    {
        private const double FtPerM = 1.0 / 0.3048;
        private static double ToFt(double m) => m * FtPerM;
        private static double ToM(double ft) => Math.Round(ft * 0.3048, 4);

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            if (FamilyTools.Handles(tool)) return FamilyTools.Run(app, tool, a);
            if (Extra.TryRun(app, tool, a, out var extra)) return extra;

            var uidoc = app.ActiveUIDocument
                ?? throw new InvalidOperationException("Nenhum modelo aberto no Revit.");
            var doc = uidoc.Document;

            switch (tool)
            {
                case "get_model_info": return ModelInfo(doc);
                case "get_selection": return uidoc.Selection.GetElementIds().Select(id => Summary(doc, doc.GetElement(id))).ToList();
                case "list_categories": return ListCategories(doc);
                case "list_elements": return ListElements(doc, a);
                case "get_parameters": return GetParameters(doc, a);
                case "set_parameter": return SetParameter(doc, a);
                case "select_elements": return SelectElements(uidoc, a);
                case "list_levels": return ListLevels(doc);
                case "list_views": return ListViews(doc, a);
                case "get_bounding_box": return BoundingBox(doc, a);
                case "list_family_types": return ListFamilyTypes(doc, a);
                case "place_family_instances": return PlaceInstances(doc, a);
                case "move_elements": return MoveElements(doc, a);
                case "delete_elements": return DeleteElements(doc, a);
                case "duplicate_type": return DuplicateType(doc, a);
                case "change_type": return ChangeType(doc, a);
                case "copy_elements": return CopyElements(doc, a);
                default: throw new ArgumentException($"Ferramenta desconhecida: {tool}");
            }
        }

        // ---------- helpers ----------

        private static string Str(JsonElement a, string name, string def = null) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(name, out var v) && v.ValueKind != JsonValueKind.Null
                ? (v.ValueKind == JsonValueKind.String ? v.GetString() : v.ToString())
                : def;

        private static double Num(JsonElement a, string name, double def = 0) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number
                ? v.GetDouble() : def;

        private static bool Bool(JsonElement a, string name, bool def = false) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(name, out var v) &&
            (v.ValueKind == JsonValueKind.True || v.ValueKind == JsonValueKind.False) ? v.GetBoolean() : def;

        private static long Id(JsonElement a, string name)
        {
            if (a.ValueKind == JsonValueKind.Object && a.TryGetProperty(name, out var v))
            {
                if (v.ValueKind == JsonValueKind.Number) return v.GetInt64();
                if (v.ValueKind == JsonValueKind.String && long.TryParse(v.GetString(), out var l)) return l;
            }
            throw new ArgumentException($"Parâmetro obrigatório ausente: {name}");
        }

        private static List<ElementId> Ids(JsonElement a, string name)
        {
            if (!(a.ValueKind == JsonValueKind.Object && a.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Array))
                throw new ArgumentException($"Parâmetro obrigatório ausente: {name} (lista de IDs)");
            return v.EnumerateArray()
                .Select(x => x.ValueKind == JsonValueKind.Number ? x.GetInt64() : long.Parse(x.GetString()))
                .Select(l => new ElementId(l)).ToList();
        }

        private static Element Get(Document doc, long id) =>
            doc.GetElement(new ElementId(id)) ?? throw new ArgumentException($"Elemento {id} não encontrado.");

        private static ElementId ResolveCategory(Document doc, string cat)
        {
            if (string.IsNullOrWhiteSpace(cat)) throw new ArgumentException("Informe a categoria.");
            if (cat.StartsWith("OST_", StringComparison.OrdinalIgnoreCase) &&
                Enum.TryParse<BuiltInCategory>(cat, true, out var bic))
                return new ElementId(bic);
            foreach (Category c in doc.Settings.Categories)
                if (string.Equals(c.Name, cat, StringComparison.OrdinalIgnoreCase)) return c.Id;
            throw new ArgumentException($"Categoria '{cat}' não encontrada. Use list_categories para ver os nomes.");
        }

        private static object Summary(Document doc, Element e)
        {
            if (e == null) return null;
            var type = doc.GetElement(e.GetTypeId());
            var level = e.LevelId != ElementId.InvalidElementId ? doc.GetElement(e.LevelId)?.Name : null;
            return new
            {
                id = e.Id.Value,
                name = e.Name,
                category = e.Category?.Name,
                family = (e as FamilyInstance)?.Symbol?.FamilyName ?? (type as ElementType)?.FamilyName,
                type = type?.Name,
                level
            };
        }

        // ---------- tools ----------

        private static object ModelInfo(Document doc)
        {
            var pi = doc.ProjectInformation;
            return new
            {
                title = doc.Title,
                path = doc.PathName,
                is_workshared = doc.IsWorkshared,
                is_family = doc.IsFamilyDocument,
                active_view = doc.ActiveView?.Name,
                active_view_type = doc.ActiveView?.ViewType.ToString(),
                project_name = pi?.Name,
                project_number = pi?.Number,
                client = pi?.ClientName,
                levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).GetElementCount(),
                units_note = "Ferramentas usam metros e graus."
            };
        }

        private static object ListCategories(Document doc)
        {
            var list = new List<Category>();
            foreach (Category c in doc.Settings.Categories)
                if (c.CategoryType == CategoryType.Model || c.CategoryType == CategoryType.Annotation) list.Add(c);
            return list.OrderBy(c => c.Name)
                .Select(c => new { name = c.Name, builtin = c.BuiltInCategory.ToString(), type = c.CategoryType.ToString() })
                .ToList();
        }

        private static object ListElements(Document doc, JsonElement a)
        {
            var catId = ResolveCategory(doc, Str(a, "category"));
            int limit = (int)Num(a, "limit", 200);
            bool onlyView = Bool(a, "active_view_only");

            var col = onlyView ? new FilteredElementCollector(doc, doc.ActiveView.Id) : new FilteredElementCollector(doc);
            var all = col.OfCategoryId(catId).WhereElementIsNotElementType().ToElements();
            return new
            {
                total = all.Count,
                returned = Math.Min(all.Count, limit),
                elements = all.Take(limit).Select(e => Summary(doc, e)).ToList()
            };
        }

        private static string Bip(Parameter p) =>
            p.Definition is InternalDefinition idf && idf.BuiltInParameter != BuiltInParameter.INVALID
                ? idf.BuiltInParameter.ToString() : null;

        private static object ParamInfo(Parameter p) => new
        {
            name = p.Definition?.Name,
            builtin = Bip(p),
            value = p.StorageType == StorageType.String ? p.AsString() : (p.AsValueString() ?? RawValue(p)),
            storage = p.StorageType.ToString(),
            read_only = p.IsReadOnly,
            shared = p.IsShared
        };

        private static string RawValue(Parameter p) => p.StorageType switch
        {
            StorageType.Integer => p.AsInteger().ToString(),
            StorageType.Double => p.AsDouble().ToString(CultureInfo.InvariantCulture),
            StorageType.ElementId => p.AsElementId()?.Value.ToString(),
            _ => p.AsString()
        };

        private static object GetParameters(Document doc, JsonElement a)
        {
            var e = Get(doc, Id(a, "element_id"));
            var inst = e.Parameters.Cast<Parameter>().Where(p => p.Definition != null)
                .OrderBy(p => p.Definition.Name).Select(ParamInfo).ToList();
            object typeParams = null;
            if (Bool(a, "include_type") && doc.GetElement(e.GetTypeId()) is Element t)
                typeParams = t.Parameters.Cast<Parameter>().Where(p => p.Definition != null)
                    .OrderBy(p => p.Definition.Name).Select(ParamInfo).ToList();
            return new { element = Summary(doc, e), instance_parameters = inst, type_parameters = typeParams };
        }

        private static object SetParameter(Document doc, JsonElement a)
        {
            var e = Get(doc, Id(a, "element_id"));
            string name = Str(a, "parameter");
            string builtin = Str(a, "builtin");
            string value = Str(a, "value") ?? throw new ArgumentException("Informe 'value'.");
            if (name == null && builtin == null) throw new ArgumentException("Informe 'parameter' (nome) ou 'builtin' (ex.: CURTAINGRID_SPACING_1).");

            if (Bool(a, "on_type")) e = doc.GetElement(e.GetTypeId()) ?? e;

            Parameter p;
            if (builtin != null)
            {
                if (!Enum.TryParse<BuiltInParameter>(builtin, true, out var bip))
                    throw new ArgumentException($"BuiltInParameter '{builtin}' inválido.");
                p = e.get_Parameter(bip) ?? throw new ArgumentException($"O elemento {e.Id.Value} não tem o parâmetro {builtin}.");
                name ??= p.Definition?.Name ?? builtin;
            }
            else
            {
                var matches = e.Parameters.Cast<Parameter>().Where(x => x.Definition?.Name == name).ToList();
                if (matches.Count == 0) throw new ArgumentException($"Parâmetro '{name}' não existe no elemento {e.Id.Value}.");
                var editable = matches.Where(x => !x.IsReadOnly).ToList();
                if (editable.Count == 0) throw new InvalidOperationException($"Parâmetro '{name}' é somente leitura.");
                if (editable.Count > 1)
                    throw new ArgumentException($"Há {editable.Count} parâmetros editáveis chamados '{name}'. Use 'builtin' com um destes: " +
                        string.Join(", ", editable.Select(x => $"{Bip(x)} (atual: {x.AsValueString()})")));
                p = editable[0];
            }
            if (p.IsReadOnly) throw new InvalidOperationException($"Parâmetro '{name}' é somente leitura.");

            using var t = new Transaction(doc, $"Claude MCP: {name}");
            t.Start();
            bool ok = p.StorageType switch
            {
                StorageType.String => p.Set(value),
                StorageType.Integer => int.TryParse(value, out var i) ? p.Set(i) : p.SetValueString(value),
                StorageType.Double => p.SetValueString(value),
                StorageType.ElementId => long.TryParse(value, out var l) && p.Set(new ElementId(l)),
                _ => false
            };
            if (!ok) { t.RollBack(); throw new InvalidOperationException($"O Revit recusou o valor '{value}' para '{name}'. Para números, use as unidades do projeto (ex.: \"1.20\" ou \"120 cm\")."); }
            t.Commit();
            return new { element_id = e.Id.Value, parameter = name, new_value = p.AsValueString() ?? p.AsString() };
        }

        private static object SelectElements(UIDocument uidoc, JsonElement a)
        {
            var ids = Ids(a, "element_ids");
            uidoc.Selection.SetElementIds(ids);
            if (Bool(a, "zoom", true) && ids.Count > 0) uidoc.ShowElements(ids);
            return new { selected = ids.Count };
        }

        private static object ListLevels(Document doc) =>
            new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>()
                .OrderBy(l => l.Elevation)
                .Select(l => new { id = l.Id.Value, name = l.Name, elevation_m = ToM(l.Elevation) }).ToList();

        private static object ListViews(Document doc, JsonElement a)
        {
            string type = Str(a, "view_type");
            return new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>()
                .Where(v => !v.IsTemplate)
                .Where(v => type == null || string.Equals(v.ViewType.ToString(), type, StringComparison.OrdinalIgnoreCase))
                .OrderBy(v => v.ViewType.ToString()).ThenBy(v => v.Name)
                .Select(v => new { id = v.Id.Value, name = v.Name, view_type = v.ViewType.ToString() }).ToList();
        }

        private static object BoundingBox(Document doc, JsonElement a)
        {
            var e = Get(doc, Id(a, "element_id"));
            var bb = e.get_BoundingBox(null) ?? throw new InvalidOperationException("Elemento sem geometria (sem bounding box).");
            return new
            {
                element = Summary(doc, e),
                min = new { x = ToM(bb.Min.X), y = ToM(bb.Min.Y), z = ToM(bb.Min.Z) },
                max = new { x = ToM(bb.Max.X), y = ToM(bb.Max.Y), z = ToM(bb.Max.Z) },
                size = new { x = ToM(bb.Max.X - bb.Min.X), y = ToM(bb.Max.Y - bb.Min.Y), z = ToM(bb.Max.Z - bb.Min.Z) }
            };
        }

        private static object ListFamilyTypes(Document doc, JsonElement a)
        {
            var col = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol));
            string cat = Str(a, "category");
            if (cat != null) col = col.OfCategoryId(ResolveCategory(doc, cat));
            return col.Cast<FamilySymbol>()
                .OrderBy(s => s.FamilyName).ThenBy(s => s.Name)
                .Select(s => new { type_id = s.Id.Value, family = s.FamilyName, type = s.Name, category = s.Category?.Name })
                .ToList();
        }

        private static object PlaceInstances(Document doc, JsonElement a)
        {
            var symbol = Get(doc, Id(a, "type_id")) as FamilySymbol
                ?? throw new ArgumentException("type_id não é um tipo de família (use list_family_types).");
            Level level = null;
            if (a.TryGetProperty("level_id", out _)) level = Get(doc, Id(a, "level_id")) as Level;

            if (!a.TryGetProperty("points", out var pts) || pts.ValueKind != JsonValueKind.Array)
                throw new ArgumentException("Informe 'points': lista de {x, y, z, rotation_deg} em metros.");

            var created = new List<long>();
            using var t = new Transaction(doc, $"Claude MCP: inserir {symbol.FamilyName}");
            t.Start();
            if (!symbol.IsActive) { symbol.Activate(); doc.Regenerate(); }

            var rotations = new List<(ElementId id, XYZ p, double deg)>();
            foreach (var pt in pts.EnumerateArray())
            {
                var p = new XYZ(ToFt(Num(pt, "x")), ToFt(Num(pt, "y")), ToFt(Num(pt, "z")));
                var fi = level != null
                    ? doc.Create.NewFamilyInstance(p, symbol, level, StructuralType.NonStructural)
                    : doc.Create.NewFamilyInstance(p, symbol, StructuralType.NonStructural);
                created.Add(fi.Id.Value);
                double deg = Num(pt, "rotation_deg");
                if (Math.Abs(deg) > 1e-9) rotations.Add((fi.Id, p, deg));
            }
            if (rotations.Count > 0)
            {
                doc.Regenerate();
                foreach (var r in rotations)
                    ElementTransformUtils.RotateElement(doc, r.id, Line.CreateBound(r.p, r.p + XYZ.BasisZ), r.deg * Math.PI / 180.0);
            }
            t.Commit();
            return new { created = created.Count, element_ids = created };
        }

        private static object MoveElements(Document doc, JsonElement a)
        {
            var ids = Ids(a, "element_ids");
            var v = new XYZ(ToFt(Num(a, "dx")), ToFt(Num(a, "dy")), ToFt(Num(a, "dz")));
            using var t = new Transaction(doc, "Claude MCP: mover");
            t.Start();
            ElementTransformUtils.MoveElements(doc, ids, v);
            t.Commit();
            return new { moved = ids.Count };
        }

        private static object DeleteElements(Document doc, JsonElement a)
        {
            var ids = Ids(a, "element_ids");
            using var t = new Transaction(doc, "Claude MCP: excluir");
            t.Start();
            var deleted = doc.Delete(ids);
            t.Commit();
            return new { requested = ids.Count, deleted_total_including_dependents = deleted.Count, note = "Desfazível com Ctrl+Z no Revit." };
        }

        private static object DuplicateType(Document doc, JsonElement a)
        {
            var src = Get(doc, Id(a, "source_id"));
            var type = src as ElementType ?? doc.GetElement(src.GetTypeId()) as ElementType
                ?? throw new ArgumentException("source_id não é um tipo nem um elemento com tipo.");
            string newName = Str(a, "new_name") ?? throw new ArgumentException("Informe 'new_name'.");

            using var t = new Transaction(doc, $"Claude MCP: duplicar tipo '{type.Name}'");
            t.Start();
            var dup = type.Duplicate(newName);
            t.Commit();
            return new { new_type_id = dup.Id.Value, name = dup.Name, duplicated_from = type.Name, category = dup.Category?.Name };
        }

        private static object ChangeType(Document doc, JsonElement a)
        {
            var ids = Ids(a, "element_ids");
            var typeId = new ElementId(Id(a, "type_id"));
            if (!(doc.GetElement(typeId) is ElementType)) throw new ArgumentException("type_id não é um tipo.");
            using var t = new Transaction(doc, "Claude MCP: trocar tipo");
            t.Start();
            int n = 0;
            foreach (var id in ids) { doc.GetElement(id)?.ChangeTypeId(typeId); n++; }
            t.Commit();
            return new { changed = n, type = doc.GetElement(typeId).Name };
        }

        private static object CopyElements(Document doc, JsonElement a)
        {
            var ids = Ids(a, "element_ids");
            var v = new XYZ(ToFt(Num(a, "dx")), ToFt(Num(a, "dy")), ToFt(Num(a, "dz")));
            using var t = new Transaction(doc, "Claude MCP: copiar");
            t.Start();
            var copies = ElementTransformUtils.CopyElements(doc, ids, v);
            t.Commit();
            return new { created = copies.Count, element_ids = copies.Select(i => i.Value).ToList() };
        }
    }
}
