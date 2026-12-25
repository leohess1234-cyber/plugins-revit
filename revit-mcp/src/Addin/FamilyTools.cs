using System.Globalization;
using System.Text;
using System.Text.Json;
using Autodesk.Revit.ApplicationServices;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Ferramentas de criação/edição de famílias (.rfa). Unidades: METROS e GRAUS.
    /// Os documentos de família ficam abertos em segundo plano e são referenciados por uma "chave" (doc).
    /// </summary>
    internal static class FamilyTools
    {
        private const double FtPerM = 1.0 / 0.3048;
        private static double Ft(double m) => m * FtPerM;
        private static double M(double ft) => Math.Round(ft * 0.3048, 5);

        private static readonly Dictionary<string, Document> Docs =
            new Dictionary<string, Document>(StringComparer.OrdinalIgnoreCase);

        public static bool Handles(string tool) => tool != null && tool.StartsWith("family_", StringComparison.Ordinal);

        public static object Run(UIApplication uiapp, string tool, JsonElement a)
        {
            var app = uiapp.Application;
            switch (tool)
            {
                case "family_list_templates": return ListTemplates(app, a);
                case "family_new": return New(app, a);
                case "family_open": return Open(app, a);
                case "family_list_docs": return ListDocs(app);
                case "family_info": return Info(Key(app, a), D(app, a));
                case "family_add_parameter": return AddParameter(D(app, a), a);
                case "family_set_parameter": return SetParameter(D(app, a), a);
                case "family_add_extrusion": return AddExtrusion(D(app, a), a);
                case "family_add_symbolic_lines": return AddSymbolicLines(D(app, a), a);
                case "family_delete_elements": return Delete(D(app, a), a);
                case "family_add_opening": return AddOpening(D(app, a), a);
                case "family_cut_geometry": return CutGeometry(D(app, a), a);
                case "family_save": return Save(app, a);
                case "family_close": return Close(app, a);
                case "family_load_into_project": return LoadIntoProject(uiapp, a);
                default: throw new ArgumentException($"Ferramenta de família desconhecida: {tool}");
            }
        }

        // ---------- helpers JSON ----------

        private static bool Has(JsonElement a, string n) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(n, out var v) && v.ValueKind != JsonValueKind.Null;

        private static string Str(JsonElement a, string n, string def = null) =>
            Has(a, n) ? (a.GetProperty(n).ValueKind == JsonValueKind.String ? a.GetProperty(n).GetString() : a.GetProperty(n).ToString()) : def;

        private static double Num(JsonElement a, string n, double def = 0)
        {
            if (!Has(a, n)) return def;
            var v = a.GetProperty(n);
            if (v.ValueKind == JsonValueKind.Number) return v.GetDouble();
            if (v.ValueKind == JsonValueKind.String && double.TryParse(v.GetString().Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var d)) return d;
            return def;
        }

        private static bool Bool(JsonElement a, string n, bool def = false) =>
            Has(a, n) && (a.GetProperty(n).ValueKind == JsonValueKind.True || a.GetProperty(n).ValueKind == JsonValueKind.False)
                ? a.GetProperty(n).GetBoolean() : def;

        private static XYZ Pt(JsonElement v, bool meters = true)
        {
            if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() < 2)
                throw new ArgumentException("Ponto/vetor deve ser [x, y, z].");
            double x = v[0].GetDouble(), y = v[1].GetDouble(), z = v.GetArrayLength() > 2 ? v[2].GetDouble() : 0;
            return meters ? new XYZ(Ft(x), Ft(y), Ft(z)) : new XYZ(x, y, z);
        }

        private static double[] Arr(XYZ p) => new[] { M(p.X), M(p.Y), M(p.Z) };
        private static double[] Dir(XYZ p) => new[] { Math.Round(p.X, 4), Math.Round(p.Y, 4), Math.Round(p.Z, 4) };

        private static string Norm(string s)
        {
            if (s == null) return "";
            var f = s.Normalize(NormalizationForm.FormD);
            var sb = new StringBuilder();
            foreach (var c in f)
                if (CharUnicodeInfo.GetUnicodeCategory(c) != UnicodeCategory.NonSpacingMark)
                    sb.Append(c);
            return sb.ToString().ToLowerInvariant();
        }

        // ---------- documentos ----------

        private static string Key(Application app, JsonElement a) => Str(a, "doc") ?? throw new ArgumentException("Informe 'doc' (chave do documento de família).");

        private static Document D(Application app, JsonElement a)
        {
            string key = Key(app, a);
            if (Docs.TryGetValue(key, out var d) && d.IsValidObject) return d;
            foreach (Document od in app.Documents)
            {
                if (!od.IsFamilyDocument) continue;
                var t = Path.GetFileNameWithoutExtension(od.Title);
                if (string.Equals(t, key, StringComparison.OrdinalIgnoreCase) || string.Equals(od.Title, key, StringComparison.OrdinalIgnoreCase))
                {
                    Docs[key] = od;
                    return od;
                }
            }
            throw new ArgumentException($"Documento de família '{key}' não está aberto. Use family_list_docs.");
        }

        private static string Register(Document d, string wanted)
        {
            string baseKey = string.IsNullOrWhiteSpace(wanted) ? Path.GetFileNameWithoutExtension(d.Title) : wanted;
            string key = baseKey; int i = 2;
            while (Docs.TryGetValue(key, out var ex) && ex.IsValidObject && !ex.Equals(d)) key = $"{baseKey} ({i++})";
            Docs[key] = d;
            return key;
        }

        private static string TemplateRoot(Application app)
        {
            var root = app.FamilyTemplatePath;
            if (string.IsNullOrWhiteSpace(root) || !Directory.Exists(root))
                root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "Autodesk", "RVT 2025", "Family Templates");
            return root;
        }

        private static IEnumerable<string> AllTemplates(Application app)
        {
            var root = TemplateRoot(app);
            if (!Directory.Exists(root)) return Enumerable.Empty<string>();
            return Directory.EnumerateFiles(root, "*.rft", SearchOption.AllDirectories);
        }

        private static object ListTemplates(Application app, JsonElement a)
        {
            string f = Norm(Str(a, "filter"));
            var root = TemplateRoot(app);
            var list = AllTemplates(app)
                .Where(p => string.IsNullOrEmpty(f) || Norm(Path.GetFileName(p)).Contains(f))
                .Select(p => Path.GetRelativePath(root, p)).OrderBy(p => p).Take(200).ToList();
            return new { root, count = list.Count, templates = list };
        }

        private static string ResolveTemplate(Application app, string t)
        {
            if (string.IsNullOrWhiteSpace(t)) throw new ArgumentException("Informe 'template' (nome ou caminho do .rft).");
            if (File.Exists(t)) return t;
            var all = AllTemplates(app).ToList();
            string n = Norm(t.EndsWith(".rft", StringComparison.OrdinalIgnoreCase) ? t : t + ".rft");
            var exact = all.FirstOrDefault(p => Norm(Path.GetFileName(p)) == n);
            if (exact != null) return exact;
            string part = Norm(Path.GetFileNameWithoutExtension(t));
            var hits = all.Where(p => Norm(Path.GetFileName(p)).Contains(part)).ToList();
            if (hits.Count == 1) return hits[0];
            if (hits.Count > 1)
                throw new ArgumentException("Mais de um template encontrado: " + string.Join(" | ", hits.Select(Path.GetFileName).Take(15)));
            throw new ArgumentException($"Template '{t}' não encontrado em {TemplateRoot(app)}. Use family_list_templates.");
        }

        private static void EnsureType(Document d, string name)
        {
            var fm = d.FamilyManager;
            if (fm.CurrentType != null) return;
            using var t = Start(d, "Claude MCP: criar tipo");
            fm.NewType(string.IsNullOrWhiteSpace(name) ? "Padrão" : name);
            t.Commit();
        }

        private static object New(Application app, JsonElement a)
        {
            string path = ResolveTemplate(app, Str(a, "template"));
            var d = app.NewFamilyDocument(path)
                ?? throw new InvalidOperationException("O Revit não conseguiu criar a família a partir do template.");
            string key = Register(d, Str(a, "name"));
            EnsureType(d, Str(a, "type_name"));
            return new { doc = key, template = path, info = Info(key, d) };
        }

        private static object Open(Application app, JsonElement a)
        {
            string path = Str(a, "path") ?? throw new ArgumentException("Informe 'path' do .rfa.");
            if (!File.Exists(path)) throw new ArgumentException($"Arquivo não encontrado: {path}");
            var d = app.OpenDocumentFile(path);
            if (!d.IsFamilyDocument) throw new ArgumentException("O arquivo não é uma família.");
            string key = Register(d, Str(a, "name"));
            EnsureType(d, null);
            return new { doc = key, info = Info(key, d) };
        }

        private static object ListDocs(Application app)
        {
            var res = new List<object>();
            foreach (var kv in Docs.ToList())
            {
                if (!kv.Value.IsValidObject) { Docs.Remove(kv.Key); continue; }
                res.Add(new { doc = kv.Key, title = kv.Value.Title, path = kv.Value.PathName, modified = kv.Value.IsModified });
            }
            foreach (Document od in app.Documents)
                if (od.IsFamilyDocument && !Docs.Values.Any(v => v.IsValidObject && v.Equals(od)))
                    res.Add(new { doc = Path.GetFileNameWithoutExtension(od.Title), title = od.Title, path = od.PathName, modified = od.IsModified });
            return res;
        }

        // ---------- transações ----------

        private class SwallowWarnings : IFailuresPreprocessor
        {
            public FailureProcessingResult PreprocessFailures(FailuresAccessor fa)
            {
                foreach (var f in fa.GetFailureMessages())
                    if (f.GetSeverity() == FailureSeverity.Warning) fa.DeleteWarning(f);
                return FailureProcessingResult.Continue;
            }
        }

        private static Transaction Start(Document d, string name)
        {
            var t = new Transaction(d, name);
            var o = t.GetFailureHandlingOptions();
            o.SetFailuresPreprocessor(new SwallowWarnings());
            t.SetFailureHandlingOptions(o);
            t.Start();
            return t;
        }

        // ---------- info ----------

        private static object ParamValue(Document d, FamilyParameter p)
        {
            var ft = d.FamilyManager.CurrentType;
            if (ft == null || !ft.HasValue(p)) return null;
            var spec = p.Definition.GetDataType();
            switch (p.StorageType)
            {
                case StorageType.Double:
                    double v = ft.AsDouble(p) ?? 0;
                    if (spec == SpecTypeId.Length) return M(v);
                    if (spec == SpecTypeId.Angle) return Math.Round(v * 180 / Math.PI, 4);
                    return v;
                case StorageType.Integer: return ft.AsInteger(p);
                case StorageType.String: return ft.AsString(p);
                case StorageType.ElementId:
                    var id = ft.AsElementId(p);
                    return id == null || id == ElementId.InvalidElementId ? null : d.GetElement(id)?.Name;
            }
            return null;
        }

        private static string SafeLabel(Dimension dm)
        {
            try { return dm.FamilyLabel?.Definition?.Name; } catch { return null; }
        }

        private static BoundingBoxXYZ SafeBox(Element e)
        {
            try { return e.get_BoundingBox(null); } catch { return null; }
        }

        private static object Info(string key, Document d)
        {
            var fm = d.FamilyManager;
            var cat = d.OwnerFamily?.FamilyCategory;
            var walls = new FilteredElementCollector(d).OfClass(typeof(Wall)).Cast<Wall>().Select(w => new
            {
                id = w.Id.Value,
                width = M(w.Width),
                exterior_direction = Dir(w.Orientation),
                line = (w.Location as LocationCurve)?.Curve is Curve c ? new[] { Arr(c.GetEndPoint(0)), Arr(c.GetEndPoint(1)) } : null
            }).ToList();

            return new
            {
                doc = key,
                title = d.Title,
                path = d.PathName,
                category = cat?.Name,
                subcategories = cat == null ? new List<string>() : cat.SubCategories.Cast<Category>().Select(s => s.Name).OrderBy(s => s).ToList(),
                types = fm.Types.Cast<FamilyType>().Select(t => t.Name).ToList(),
                current_type = fm.CurrentType?.Name,
                parameters = fm.Parameters.Cast<FamilyParameter>().Select(p => new
                {
                    name = p.Definition.Name,
                    instance = p.IsInstance,
                    spec = p.Definition.GetDataType()?.TypeId,
                    formula = p.Formula,
                    value = ParamValue(d, p)
                }).OrderBy(p => p.name).ToList(),
                reference_planes = new FilteredElementCollector(d).OfClass(typeof(ReferencePlane)).Cast<ReferencePlane>().Select(r => new
                {
                    id = r.Id.Value, name = r.Name, normal = Dir(r.Normal), point = Arr(r.BubbleEnd), point2 = Arr(r.FreeEnd)
                }).ToList(),
                levels = new FilteredElementCollector(d).OfClass(typeof(Level)).Cast<Level>().Select(l => new { id = l.Id.Value, name = l.Name, elevation = M(l.Elevation) }).ToList(),
                host_walls = walls,
                geometry = new FilteredElementCollector(d).WhereElementIsNotElementType()
                    .Where(e => e is GenericForm || e is Opening || e is FamilyInstance || e is Dimension || e is CurveElement)
                    .Select(e => new
                    {
                        id = e.Id.Value,
                        kind = e.GetType().Name,
                        solid = (e as GenericForm)?.IsSolid,
                        subcategory = (e as GenericForm)?.Subcategory?.Name,
                        label = (e as Dimension) is Dimension dm ? SafeLabel(dm) : null,
                        bbox = SafeBox(e) is BoundingBoxXYZ bb ? new[] { Arr(bb.Min), Arr(bb.Max) } : null
                    }).Take(300).ToList(),
                views = new FilteredElementCollector(d).OfClass(typeof(View)).Cast<View>()
                    .Where(v => !v.IsTemplate).Select(v => new { id = v.Id.Value, name = v.Name, type = v.ViewType.ToString() }).ToList()
            };
        }

        // ---------- parâmetros ----------

        private static ForgeTypeId Spec(string kind)
        {
            switch (Norm(kind ?? "length"))
            {
                case "length": case "comprimento": return SpecTypeId.Length;
                case "angle": case "angulo": return SpecTypeId.Angle;
                case "number": case "numero": return SpecTypeId.Number;
                case "integer": case "inteiro": return SpecTypeId.Int.Integer;
                case "yesno": case "simnao": case "bool": case "boolean": return SpecTypeId.Boolean.YesNo;
                case "text": case "texto": case "string": return SpecTypeId.String.Text;
                case "material": return SpecTypeId.Reference.Material;
                case "area": return SpecTypeId.Area;
                case "volume": return SpecTypeId.Volume;
                default: throw new ArgumentException($"Tipo de parâmetro '{kind}' inválido. Use length, angle, number, integer, yesno, text, material, area, volume.");
            }
        }

        private static ForgeTypeId Group(string g, ForgeTypeId spec)
        {
            switch (Norm(g ?? ""))
            {
                case "": return spec == SpecTypeId.Reference.Material ? GroupTypeId.Materials
                              : (spec == SpecTypeId.Length || spec == SpecTypeId.Angle) ? GroupTypeId.Geometry : GroupTypeId.Data;
                case "dimensions": case "dimensoes": case "geometry": case "geometria": return GroupTypeId.Geometry;
                case "materials": case "materiais": return GroupTypeId.Materials;
                case "constraints": case "restricoes": return GroupTypeId.Constraints;
                case "identity": case "identidade": return GroupTypeId.IdentityData;
                case "text": case "texto": return GroupTypeId.Text;
                case "graphics": case "graficos": return GroupTypeId.Graphics;
                case "construction": case "construcao": return GroupTypeId.Construction;
                default: return GroupTypeId.Data;
            }
        }

        private static ElementId MaterialId(Document d, string name, bool create = true)
        {
            var mat = new FilteredElementCollector(d).OfClass(typeof(Material)).Cast<Material>()
                .FirstOrDefault(m => string.Equals(m.Name, name, StringComparison.OrdinalIgnoreCase));
            if (mat != null) return mat.Id;
            if (!create) throw new ArgumentException($"Material '{name}' não encontrado.");
            return Material.Create(d, name);
        }

        private static FamilyParameter Param(Document d, string name) =>
            d.FamilyManager.get_Parameter(name) ?? throw new ArgumentException($"Parâmetro '{name}' não existe na família.");

        private static void SetValue(Document d, FamilyParameter p, JsonElement v)
        {
            var fm = d.FamilyManager;
            var spec = p.Definition.GetDataType();
            switch (p.StorageType)
            {
                case StorageType.Double:
                    double x = v.ValueKind == JsonValueKind.Number ? v.GetDouble()
                        : double.Parse(v.GetString().Replace(',', '.'), CultureInfo.InvariantCulture);
                    if (spec == SpecTypeId.Length) x = Ft(x);
                    else if (spec == SpecTypeId.Angle) x = x * Math.PI / 180.0;
                    fm.Set(p, x);
                    break;
                case StorageType.Integer:
                    int i = v.ValueKind == JsonValueKind.True ? 1 : v.ValueKind == JsonValueKind.False ? 0
                        : v.ValueKind == JsonValueKind.Number ? (int)Math.Round(v.GetDouble()) : int.Parse(v.GetString());
                    fm.Set(p, i);
                    break;
                case StorageType.String:
                    fm.Set(p, v.ValueKind == JsonValueKind.String ? v.GetString() : v.ToString());
                    break;
                case StorageType.ElementId:
                    fm.Set(p, MaterialId(d, v.GetString()));
                    break;
            }
        }

        private static object AddParameter(Document d, JsonElement a)
        {
            string name = Str(a, "name") ?? throw new ArgumentException("Informe 'name'.");
            var spec = Spec(Str(a, "kind"));
            var fm = d.FamilyManager;
            using var t = Start(d, $"Claude MCP: parâmetro {name}");
            var p = fm.get_Parameter(name) ?? fm.AddParameter(name, Group(Str(a, "group"), spec), spec, Bool(a, "instance"));
            if (Has(a, "formula")) fm.SetFormula(p, Str(a, "formula"));
            else if (Has(a, "value")) SetValue(d, p, a.GetProperty("value"));
            t.Commit();
            return new { name, instance = p.IsInstance, value = ParamValue(d, p), formula = p.Formula };
        }

        private static object SetParameter(Document d, JsonElement a)
        {
            string name = Str(a, "name") ?? throw new ArgumentException("Informe 'name'.");
            var fm = d.FamilyManager;
            using var t = Start(d, $"Claude MCP: valor {name}");
            if (Has(a, "type_name"))
            {
                var tn = Str(a, "type_name");
                var ft = fm.Types.Cast<FamilyType>().FirstOrDefault(x => string.Equals(x.Name, tn, StringComparison.OrdinalIgnoreCase))
                    ?? fm.NewType(tn);
                fm.CurrentType = ft;
            }
            var p = Param(d, name);
            if (Has(a, "formula")) fm.SetFormula(p, Str(a, "formula") == "" ? null : Str(a, "formula"));
            if (Has(a, "value")) SetValue(d, p, a.GetProperty("value"));
            t.Commit();
            return new { name, type = fm.CurrentType?.Name, value = ParamValue(d, p), formula = p.Formula };
        }

        // ---------- geometria ----------

        private static (Plane plane, XYZ x, XYZ y) MakePlane(JsonElement a)
        {
            if (!Has(a, "plane")) throw new ArgumentException("Informe 'plane': {origin:[x,y,z], normal:[x,y,z]}.");
            var pl = a.GetProperty("plane");
            XYZ o = Has(pl, "origin") ? Pt(pl.GetProperty("origin")) : XYZ.Zero;
            XYZ n = Pt(pl.GetProperty("normal"), meters: false).Normalize();
            XYZ x;
            if (Has(pl, "x_dir")) x = Pt(pl.GetProperty("x_dir"), meters: false).Normalize();
            else
            {
                XYZ up = Math.Abs(n.Z) < 0.9 ? XYZ.BasisZ : XYZ.BasisX;
                x = up.CrossProduct(n).Normalize();
            }
            XYZ y = n.CrossProduct(x).Normalize();
            x = y.CrossProduct(n).Normalize();
            return (Plane.CreateByOriginAndBasis(o, x, y), x, y);
        }

        private static List<Curve> Segments(JsonElement segs, XYZ px, XYZ py)
        {
            var list = new List<Curve>();
            foreach (var s in segs.EnumerateArray())
            {
                string type = Norm(Str(s, "type") ?? "line");
                switch (type)
                {
                    case "line":
                        list.Add(Line.CreateBound(Pt(s.GetProperty("start")), Pt(s.GetProperty("end"))));
                        break;
                    case "arc":
                        list.Add(Arc.Create(Pt(s.GetProperty("start")), Pt(s.GetProperty("end")), Pt(s.GetProperty("mid"))));
                        break;
                    case "circle":
                        var c = Pt(s.GetProperty("center"));
                        double r = Ft(Num(s, "radius"));
                        if (r <= 0) throw new ArgumentException("Círculo precisa de 'radius' > 0 (em metros).");
                        var cp = Plane.CreateByOriginAndBasis(c, px, py);
                        list.Add(Arc.Create(cp, r, 0, Math.PI));
                        list.Add(Arc.Create(cp, r, Math.PI, 2 * Math.PI));
                        break;
                    case "rectangle":
                        // retângulo no plano: center, width (ao longo de x do plano), height (ao longo de y)
                        var rc = Pt(s.GetProperty("center"));
                        double w = Ft(Num(s, "width")) / 2, h = Ft(Num(s, "height")) / 2;
                        var p1 = rc - px * w - py * h; var p2 = rc + px * w - py * h;
                        var p3 = rc + px * w + py * h; var p4 = rc - px * w + py * h;
                        list.Add(Line.CreateBound(p1, p2)); list.Add(Line.CreateBound(p2, p3));
                        list.Add(Line.CreateBound(p3, p4)); list.Add(Line.CreateBound(p4, p1));
                        break;
                    default: throw new ArgumentException($"Segmento '{type}' inválido (use line, arc, circle, rectangle).");
                }
            }
            return list;
        }

        private static Category SubCat(Document d, string name)
        {
            var fam = d.OwnerFamily.FamilyCategory;
            var sub = fam.SubCategories.Cast<Category>().FirstOrDefault(c => string.Equals(c.Name, name, StringComparison.OrdinalIgnoreCase));
            return sub ?? d.Settings.Categories.NewSubcategory(fam, name);
        }

        private static FamilyParameter EnsureMaterialParam(Document d, string name)
        {
            var fm = d.FamilyManager;
            return fm.get_Parameter(name) ?? fm.AddParameter(name, GroupTypeId.Materials, SpecTypeId.Reference.Material, false);
        }

        private static object AddExtrusion(Document d, JsonElement a)
        {
            if (!Has(a, "loops")) throw new ArgumentException("Informe 'loops': lista de contornos, cada um uma lista de segmentos.");
            bool solid = Bool(a, "solid", true);
            double start = Num(a, "start", 0), end = Num(a, "end", 0.1);
            var (plane, px, py) = MakePlane(a);

            using var t = Start(d, "Claude MCP: extrusão");
            var caa = new CurveArrArray();
            foreach (var loop in a.GetProperty("loops").EnumerateArray())
            {
                var ca = new CurveArray();
                foreach (var c in Segments(loop, px, py)) ca.Append(c);
                caa.Append(ca);
            }
            var sp = SketchPlane.Create(d, plane);
            var ext = d.FamilyCreate.NewExtrusion(solid, caa, sp, Ft(end));
            ext.get_Parameter(BuiltInParameter.EXTRUSION_END_PARAM)?.Set(Ft(end));
            ext.get_Parameter(BuiltInParameter.EXTRUSION_START_PARAM)?.Set(Ft(start));

            string matNote = null;
            if (solid && Has(a, "material_param"))
            {
                var fp = EnsureMaterialParam(d, Str(a, "material_param"));
                var ep = ext.get_Parameter(BuiltInParameter.MATERIAL_ID_PARAM);
                d.FamilyManager.AssociateElementParameterToFamilyParameter(ep, fp);
                matNote = $"material ligado ao parâmetro '{fp.Definition.Name}'";
                if (Has(a, "material"))
                {
                    if (d.FamilyManager.CurrentType != null) d.FamilyManager.Set(fp, MaterialId(d, Str(a, "material")));
                }
            }
            else if (solid && Has(a, "material"))
            {
                ext.get_Parameter(BuiltInParameter.MATERIAL_ID_PARAM)?.Set(MaterialId(d, Str(a, "material")));
                matNote = $"material '{Str(a, "material")}'";
            }

            if (Has(a, "subcategory")) ext.Subcategory = SubCat(d, Str(a, "subcategory"));
            if (Has(a, "name")) ext.get_Parameter(BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)?.Set(Str(a, "name"));
            t.Commit();

            string cut = null;
            if (!solid && Bool(a, "cut_host", true))
            {
                var host = new FilteredElementCollector(d).OfClass(typeof(Wall)).FirstElement()
                           ?? new FilteredElementCollector(d).OfClass(typeof(Floor)).FirstElement()
                           ?? new FilteredElementCollector(d).OfClass(typeof(RoofBase)).FirstElement()
                           ?? new FilteredElementCollector(d).OfClass(typeof(Ceiling)).FirstElement();
                if (host == null) cut = "sem hospedeiro no template";
                else
                {
                    try
                    {
                        using var t2 = Start(d, "Claude MCP: cortar hospedeiro");
                        if (!InstanceVoidCutUtils.InstanceVoidCutExists(host, ext) && InstanceVoidCutUtils.CanBeCutWithVoid(host))
                        {
                            InstanceVoidCutUtils.AddInstanceVoidCut(d, host, ext);
                            cut = "corte do hospedeiro adicionado";
                        }
                        else cut = "corte já existente ou automático";
                        t2.Commit();
                    }
                    catch (Exception ex)
                    {
                        cut = "o Revit não aceitou o corte explícito (" + ex.Message + "); em famílias hospedadas o vazio que intersecta o hospedeiro normalmente já corta";
                    }
                }
            }

            var bb = SafeBox(ext);
            return new
            {
                id = ext.Id.Value,
                solid,
                start, end,
                material = matNote,
                subcategory = ext.Subcategory?.Name,
                host_cut = cut,
                bbox = bb == null ? null : new[] { Arr(bb.Min), Arr(bb.Max) }
            };
        }

        private static object AddSymbolicLines(Document d, JsonElement a)
        {
            if (!Has(a, "segments")) throw new ArgumentException("Informe 'segments'.");
            var (plane, px, py) = MakePlane(a);
            using var t = Start(d, "Claude MCP: linhas simbólicas");
            var sp = SketchPlane.Create(d, plane);
            GraphicsStyle gs = null;
            if (Has(a, "subcategory")) gs = SubCat(d, Str(a, "subcategory")).GetGraphicsStyle(GraphicsStyleType.Projection);
            var ids = new List<long>();
            foreach (var c in Segments(a.GetProperty("segments"), px, py))
            {
                var sc = d.FamilyCreate.NewSymbolicCurve(c, sp);
                if (gs != null) sc.LineStyle = gs;
                ids.Add(sc.Id.Value);
            }
            t.Commit();
            return new { created = ids };
        }

        private static Element HostElement(Document d) =>
            new FilteredElementCollector(d).OfClass(typeof(Wall)).FirstElement()
            ?? new FilteredElementCollector(d).OfClass(typeof(Floor)).FirstElement()
            ?? new FilteredElementCollector(d).OfClass(typeof(RoofBase)).FirstElement()
            ?? new FilteredElementCollector(d).OfClass(typeof(Ceiling)).FirstElement()
            ?? throw new InvalidOperationException("O template não tem elemento hospedeiro.");

        private static object AddOpening(Document d, JsonElement a)
        {
            if (!Has(a, "segments")) throw new ArgumentException("Informe 'segments' (contorno fechado da abertura).");
            var (plane, px, py) = MakePlane(a);
            var host = HostElement(d);
            var ca = new CurveArray();
            foreach (var c in Segments(a.GetProperty("segments"), px, py)) ca.Append(c);
            using var t = Start(d, "Claude MCP: abertura no hospedeiro");
            Opening op;
            try
            {
                // Overload com contorno livre fica em Creation.Document (Document.Create)
                op = d.Create.NewOpening(host, ca, Bool(a, "perpendicular", true));
            }
            catch (Exception ex)
            {
                t.RollBack();
                throw new InvalidOperationException("O Revit recusou a abertura com contorno livre neste hospedeiro: " + ex.Message);
            }
            t.Commit();
            var bb = SafeBox(op);
            return new { id = op.Id.Value, host = host.Id.Value, bbox = bb == null ? null : new[] { Arr(bb.Min), Arr(bb.Max) } };
        }

        private static object CutGeometry(Document d, JsonElement a)
        {
            Element Resolve(string n)
            {
                var v = Str(a, n) ?? throw new ArgumentException($"Informe '{n}' (id ou 'host').");
                if (string.Equals(v, "host", StringComparison.OrdinalIgnoreCase)) return HostElement(d);
                return d.GetElement(new ElementId(long.Parse(v))) ?? throw new ArgumentException($"Elemento {v} não encontrado.");
            }
            var cut = Resolve("cut_id");
            var cutting = Resolve("cutting_id");
            if (!SolidSolidCutUtils.CanElementCutElement(cutting, cut, out var reason))
                throw new InvalidOperationException($"O Revit não permite esse corte ({reason}).");
            using var t = Start(d, "Claude MCP: cortar geometria");
            SolidSolidCutUtils.AddCutBetweenSolids(d, cut, cutting);
            t.Commit();
            return new { cut = cut.Id.Value, cutting = cutting.Id.Value, ok = true };
        }

        private static object Delete(Document d, JsonElement a)
        {
            if (!Has(a, "element_ids")) throw new ArgumentException("Informe 'element_ids'.");
            var ids = a.GetProperty("element_ids").EnumerateArray().Select(x => new ElementId(x.GetInt64())).ToList();
            using var t = Start(d, "Claude MCP: excluir na família");
            var deleted = d.Delete(ids);
            t.Commit();
            return new { requested = ids.Count, deleted_total = deleted?.Count ?? 0 };
        }

        // ---------- salvar / fechar / carregar ----------

        private static object Save(Application app, JsonElement a)
        {
            var d = D(app, a);
            string key = Key(app, a);
            string path = Str(a, "path");
            if (string.IsNullOrWhiteSpace(path))
            {
                if (string.IsNullOrEmpty(d.PathName)) throw new ArgumentException("Informe 'path' (ex.: C:\\Users\\voce\\Desktop\\Familia.rfa).");
                d.Save();
                path = d.PathName;
            }
            else
            {
                path = Environment.ExpandEnvironmentVariables(path);
                if (!path.EndsWith(".rfa", StringComparison.OrdinalIgnoreCase)) path += ".rfa";
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                d.SaveAs(path, new SaveAsOptions { OverwriteExistingFile = Bool(a, "overwrite", true), MaximumBackups = 1 });
            }
            bool closed = false;
            if (Bool(a, "close"))
            {
                d.Close(false);
                Docs.Remove(key);
                closed = true;
            }
            return new { saved = path, closed };
        }

        private static object Close(Application app, JsonElement a)
        {
            var d = D(app, a);
            string key = Key(app, a);
            d.Close(Bool(a, "save"));
            Docs.Remove(key);
            return new { closed = key };
        }

        private class LoadOpts : IFamilyLoadOptions
        {
            public bool OnFamilyFound(bool familyInUse, out bool overwriteParameterValues)
            { overwriteParameterValues = true; return true; }

            public bool OnSharedFamilyFound(Family sharedFamily, bool familyInUse, out FamilySource source, out bool overwriteParameterValues)
            { source = FamilySource.Family; overwriteParameterValues = true; return true; }
        }

        private static object LoadIntoProject(UIApplication uiapp, JsonElement a)
        {
            var project = uiapp.ActiveUIDocument?.Document;
            if (project == null || project.IsFamilyDocument)
                throw new InvalidOperationException("Deixe um projeto (.rvt) ativo no Revit para carregar a família.");
            Family fam;
            if (Has(a, "doc"))
            {
                var d = D(uiapp.Application, a);
                fam = d.LoadFamily(project, new LoadOpts());
            }
            else
            {
                string path = Str(a, "path") ?? throw new ArgumentException("Informe 'doc' ou 'path'.");
                using var t = new Transaction(project, "Claude MCP: carregar família");
                t.Start();
                project.LoadFamily(path, new LoadOpts(), out fam);
                t.Commit();
            }
            if (fam == null) return new { loaded = false, note = "O Revit não retornou a família (talvez já carregada e idêntica)." };
            return new
            {
                loaded = true,
                family = fam.Name,
                types = fam.GetFamilySymbolIds().Select(id => new { type_id = id.Value, name = project.GetElement(id)?.Name }).ToList()
            };
        }
    }
}
