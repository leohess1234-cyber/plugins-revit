using System.Globalization;
using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Helpers compartilhados pelas ferramentas novas (escadas, modelagem, documentação, script).
    /// Unidades de entrada/saída: METROS, m², m³ e GRAUS.
    /// </summary>
    internal static class U
    {
        public const double FtPerM = 1.0 / 0.3048;
        public static double Ft(double m) => m * FtPerM;
        public static double M(double ft) => Math.Round(ft * 0.3048, 4);
        public static double M2(double ft2) => Math.Round(ft2 * 0.09290304, 4);
        public static double M3(double ft3) => Math.Round(ft3 * 0.028316846592, 4);

        // ---------- JSON ----------

        public static bool Has(JsonElement a, string n) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(n, out var v) &&
            v.ValueKind != JsonValueKind.Null && v.ValueKind != JsonValueKind.Undefined;

        public static string Str(JsonElement a, string n, string def = null)
        {
            if (!Has(a, n)) return def;
            var v = a.GetProperty(n);
            return v.ValueKind == JsonValueKind.String ? v.GetString() : v.ToString();
        }

        public static double Num(JsonElement a, string n, double def = 0)
        {
            if (!Has(a, n)) return def;
            var v = a.GetProperty(n);
            if (v.ValueKind == JsonValueKind.Number) return v.GetDouble();
            if (v.ValueKind == JsonValueKind.String &&
                double.TryParse(v.GetString().Replace(',', '.'), NumberStyles.Float, CultureInfo.InvariantCulture, out var d)) return d;
            return def;
        }

        public static bool Bool(JsonElement a, string n, bool def = false)
        {
            if (!Has(a, n)) return def;
            var v = a.GetProperty(n);
            if (v.ValueKind == JsonValueKind.True) return true;
            if (v.ValueKind == JsonValueKind.False) return false;
            if (v.ValueKind == JsonValueKind.String && bool.TryParse(v.GetString(), out var b)) return b;
            return def;
        }

        public static long? OptId(JsonElement a, string n)
        {
            if (!Has(a, n)) return null;
            var v = a.GetProperty(n);
            if (v.ValueKind == JsonValueKind.Number) return v.GetInt64();
            if (v.ValueKind == JsonValueKind.String && long.TryParse(v.GetString(), out var l)) return l;
            return null;
        }

        public static long Id(JsonElement a, string n) =>
            OptId(a, n) ?? throw new ArgumentException($"Parâmetro obrigatório ausente: {n}");

        public static List<ElementId> Ids(JsonElement a, string n, bool required = true)
        {
            if (!Has(a, n))
            {
                if (required) throw new ArgumentException($"Parâmetro obrigatório ausente: {n} (lista de IDs)");
                return null;
            }
            var v = a.GetProperty(n);
            IEnumerable<string> raw = v.ValueKind == JsonValueKind.Array
                ? v.EnumerateArray().Select(x => x.ValueKind == JsonValueKind.Number ? x.GetInt64().ToString() : x.GetString())
                : (v.GetString() ?? "").Split(new[] { ';', ',', ' ' }, StringSplitOptions.RemoveEmptyEntries);
            return raw.Select(s => new ElementId(long.Parse(s.Trim()))).ToList();
        }

        public static List<string> StrList(JsonElement a, string n)
        {
            if (!Has(a, n)) return new List<string>();
            var v = a.GetProperty(n);
            if (v.ValueKind == JsonValueKind.Array)
                return v.EnumerateArray().Select(x => x.ValueKind == JsonValueKind.String ? x.GetString() : x.ToString()).ToList();
            return (v.GetString() ?? "").Split(new[] { ';', ',' }, StringSplitOptions.RemoveEmptyEntries).Select(s => s.Trim()).ToList();
        }

        public static XYZ Pt2(JsonElement v, double z = 0)
        {
            if (v.ValueKind != JsonValueKind.Array || v.GetArrayLength() < 2)
                throw new ArgumentException("Ponto deve ser [x, y] ou [x, y, z] em metros.");
            double zz = v.GetArrayLength() > 2 ? Ft(v[2].GetDouble()) : z;
            return new XYZ(Ft(v[0].GetDouble()), Ft(v[1].GetDouble()), zz);
        }

        public static double[] Arr(XYZ p) => new[] { M(p.X), M(p.Y), M(p.Z) };

        // ---------- elementos ----------

        public static Element Get(Document doc, long id) =>
            doc.GetElement(new ElementId(id)) ?? throw new ArgumentException($"Elemento {id} não encontrado.");

        public static ElementId ResolveCategory(Document doc, string cat)
        {
            if (string.IsNullOrWhiteSpace(cat)) throw new ArgumentException("Informe a categoria.");
            if (cat.StartsWith("OST_", StringComparison.OrdinalIgnoreCase) &&
                Enum.TryParse<BuiltInCategory>(cat, true, out var bic))
                return new ElementId(bic);
            foreach (Category c in doc.Settings.Categories)
                if (string.Equals(c.Name, cat, StringComparison.OrdinalIgnoreCase)) return c.Id;
            throw new ArgumentException($"Categoria '{cat}' não encontrada. Use list_categories para ver os nomes.");
        }

        public static Level ResolveLevel(Document doc, JsonElement a, string idKey, string nameKey)
        {
            var id = OptId(a, idKey);
            if (id.HasValue) return doc.GetElement(new ElementId(id.Value)) as Level
                ?? throw new ArgumentException($"{idKey} {id} não é um nível.");
            string name = Str(a, nameKey);
            if (name == null) return null;
            var levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>().ToList();
            return levels.FirstOrDefault(l => string.Equals(l.Name, name, StringComparison.OrdinalIgnoreCase))
                ?? throw new ArgumentException($"Nível '{name}' não encontrado. Níveis: " + string.Join(" | ", levels.Select(l => l.Name)));
        }

        private static readonly BuiltInParameter[] LevelParams =
        {
            BuiltInParameter.WALL_BASE_CONSTRAINT, BuiltInParameter.LEVEL_PARAM,
            BuiltInParameter.FAMILY_LEVEL_PARAM, BuiltInParameter.INSTANCE_REFERENCE_LEVEL_PARAM,
            BuiltInParameter.INSTANCE_SCHEDULE_ONLY_LEVEL_PARAM, BuiltInParameter.STAIRS_BASE_LEVEL_PARAM,
            BuiltInParameter.SCHEDULE_LEVEL_PARAM, BuiltInParameter.RBS_START_LEVEL_PARAM,
            BuiltInParameter.ROOF_BASE_LEVEL_PARAM, BuiltInParameter.FAMILY_BASE_LEVEL_PARAM
        };

        public static ElementId LevelIdOf(Element e)
        {
            if (e.LevelId != null && e.LevelId != ElementId.InvalidElementId) return e.LevelId;
            foreach (var bip in LevelParams)
            {
                var p = e.get_Parameter(bip);
                if (p != null && p.StorageType == StorageType.ElementId)
                {
                    var id = p.AsElementId();
                    if (id != null && id != ElementId.InvalidElementId) return id;
                }
            }
            return ElementId.InvalidElementId;
        }

        public static string LevelName(Document doc, Element e)
        {
            var id = LevelIdOf(e);
            return id == ElementId.InvalidElementId ? null : doc.GetElement(id)?.Name;
        }

        public static string TypeName(Document doc, Element e) => doc.GetElement(e.GetTypeId())?.Name;

        public static string FamilyName(Document doc, Element e) =>
            (e as FamilyInstance)?.Symbol?.FamilyName ?? (doc.GetElement(e.GetTypeId()) as ElementType)?.FamilyName;

        public static object Summary(Document doc, Element e)
        {
            if (e == null) return null;
            Group g = e.GroupId != null && e.GroupId != ElementId.InvalidElementId ? doc.GetElement(e.GroupId) as Group : null;
            return new
            {
                id = e.Id.Value,
                category = e.Category?.Name,
                family = FamilyName(doc, e),
                type = TypeName(doc, e),
                level = LevelName(doc, e),
                group = g?.Name,
                pinned = e.Pinned ? true : (bool?)null
            };
        }

        public static string JoinIds(IEnumerable<ElementId> ids) => string.Join(";", ids.Select(i => i.Value));
        public static string JoinIds(IEnumerable<long> ids) => string.Join(";", ids);

        // ---------- parâmetros ----------

        public static string Bip(Parameter p) =>
            p.Definition is InternalDefinition idf && idf.BuiltInParameter != BuiltInParameter.INVALID
                ? idf.BuiltInParameter.ToString() : null;

        /// <summary>Acha um parâmetro pelo nome visível (o primeiro) ou pelo BuiltInParameter.</summary>
        public static Parameter FindParam(Element e, string name, string builtin)
        {
            if (e == null) return null;
            if (!string.IsNullOrEmpty(builtin))
            {
                if (!Enum.TryParse<BuiltInParameter>(builtin, true, out var bip))
                    throw new ArgumentException($"BuiltInParameter '{builtin}' inválido.");
                return e.get_Parameter(bip);
            }
            if (string.IsNullOrEmpty(name)) return null;
            var all = e.Parameters.Cast<Parameter>().Where(p => p.Definition?.Name == name).ToList();
            return all.FirstOrDefault(p => !p.IsReadOnly) ?? all.FirstOrDefault();
        }

        /// <summary>Parâmetro na instância; se não tiver, procura no tipo.</summary>
        public static Parameter FindParamInstOrType(Document doc, Element e, string name, string builtin)
            => FindParam(e, name, builtin) ?? FindParam(doc.GetElement(e.GetTypeId()), name, builtin);

        /// <summary>Texto como aparece no Revit.</summary>
        public static string Display(Parameter p)
        {
            if (p == null) return null;
            switch (p.StorageType)
            {
                case StorageType.String: return p.AsString();
                case StorageType.ElementId:
                    var id = p.AsElementId();
                    if (id == null || id == ElementId.InvalidElementId) return null;
                    return p.AsValueString() ?? p.Element?.Document?.GetElement(id)?.Name ?? id.Value.ToString();
                default: return p.AsValueString() ?? Raw(p);
            }
        }

        public static string Raw(Parameter p) => p.StorageType switch
        {
            StorageType.Integer => p.AsInteger().ToString(),
            StorageType.Double => p.AsDouble().ToString(CultureInfo.InvariantCulture),
            StorageType.ElementId => p.AsElementId()?.Value.ToString(),
            _ => p.AsString()
        };

        /// <summary>Valor numérico em unidades SI (m, m², m³, graus). null se não for número.</summary>
        public static double? Number(Parameter p)
        {
            if (p == null || !p.HasValue) return null;
            if (p.StorageType == StorageType.Integer) return p.AsInteger();
            if (p.StorageType != StorageType.Double) return null;
            double v = p.AsDouble();
            ForgeTypeId spec = null;
            try { spec = p.Definition.GetDataType(); } catch { }
            if (spec == SpecTypeId.Length) return M(v);
            if (spec == SpecTypeId.Area) return M2(v);
            if (spec == SpecTypeId.Volume) return M3(v);
            if (spec == SpecTypeId.Angle) return Math.Round(v * 180.0 / Math.PI, 4);
            return v;
        }

        /// <summary>Grava um valor. Números: texto nas unidades do projeto (ex.: "1.20" ou "120 cm").</summary>
        public static bool SetValue(Parameter p, string value)
        {
            switch (p.StorageType)
            {
                case StorageType.String: return p.Set(value ?? "");
                case StorageType.Integer:
                    if (int.TryParse(value, out var i)) return p.Set(i);
                    if (bool.TryParse(value, out var b)) return p.Set(b ? 1 : 0);
                    if (string.Equals(value, "sim", StringComparison.OrdinalIgnoreCase)) return p.Set(1);
                    if (string.Equals(value, "não", StringComparison.OrdinalIgnoreCase) || string.Equals(value, "nao", StringComparison.OrdinalIgnoreCase)) return p.Set(0);
                    return p.SetValueString(value);
                case StorageType.Double: return p.SetValueString(value);
                case StorageType.ElementId:
                    if (long.TryParse(value, out var l)) return p.Set(new ElementId(l));
                    return false;
                default: return false;
            }
        }

        // ---------- transações seguras ----------

        /// <summary>
        /// Executa 'body' numa transação que NUNCA abre janela no Revit:
        /// avisos são suprimidos (e devolvidos); erros desfazem tudo e viram exceção com a mensagem do Revit.
        /// dryRun = executa e desfaz (pré-visualização real).
        /// </summary>
        public static (T result, List<string> warnings, bool rolledBack) SafeTxn<T>(Document doc, string name, bool dryRun, Func<T> body)
        {
            // dry_run: grupo de transações desfeito no fim. A transação interna é "commitada" de verdade,
            // então o Revit acusa os mesmos erros/avisos que daria ao executar, e depois tudo volta.
            using var tg = new TransactionGroup(doc, "Claude MCP: " + name + (dryRun ? " (teste)" : ""));
            tg.Start();
            var pre = new SilentFailures();
            T result;
            TransactionStatus status;
            using (var t = new Transaction(doc, "Claude MCP: " + name))
            {
                ApplySilent(t, pre);
                t.Start();
                try { result = body(); }
                catch
                {
                    if (t.HasStarted() && !t.HasEnded()) t.RollBack();
                    tg.RollBack();
                    throw;
                }
                status = t.Commit();
            }
            bool failed = pre.Errors.Count > 0 || status != TransactionStatus.Committed;
            string why = pre.Errors.Count > 0 ? "Motivo: " + string.Join(" | ", pre.Errors.Distinct()) : $"Status: {status}";

            if (dryRun)
            {
                tg.RollBack();
                if (failed) throw new InvalidOperationException("Teste (dry_run): o Revit recusaria essa alteração. " + why);
                return (result, pre.Warnings, true);
            }
            if (failed)
            {
                tg.RollBack();
                throw new InvalidOperationException("O Revit recusou a alteração e nada foi mudado. " + why);
            }
            tg.Assimilate();
            return (result, pre.Warnings, false);
        }

        public static void ApplySilent(Transaction t, SilentFailures pre)
        {
            var opts = t.GetFailureHandlingOptions();
            opts.SetFailuresPreprocessor(pre);
            opts.SetForcedModalHandling(false);
            opts.SetClearAfterRollback(true);
            t.SetFailureHandlingOptions(opts);
        }
    }

    internal class SilentFailures : IFailuresPreprocessor
    {
        public List<string> Warnings { get; } = new List<string>();
        public List<string> Errors { get; } = new List<string>();

        public FailureProcessingResult PreprocessFailures(FailuresAccessor fa)
        {
            bool hasError = false;
            foreach (var f in fa.GetFailureMessages())
            {
                string text = f.GetDescriptionText();
                var ids = f.GetFailingElementIds();
                if (ids != null && ids.Count > 0) text += $" (elementos: {string.Join(";", ids.Take(20).Select(i => i.Value))})";
                if (f.GetSeverity() == FailureSeverity.Warning)
                {
                    Warnings.Add(text);
                    fa.DeleteWarning(f);
                }
                else
                {
                    Errors.Add(text);
                    hasError = true;
                }
            }
            return hasError ? FailureProcessingResult.ProceedWithRollBack : FailureProcessingResult.Continue;
        }
    }

    /// <summary>Despacha as ferramentas novas para cada módulo.</summary>
    internal static class Extra
    {
        public static bool TryRun(UIApplication app, string tool, JsonElement a, out object result)
        {
            result = null;
            if (StairTools.Handles(tool)) { result = StairTools.Run(app, tool, a); return true; }
            if (WinderTools.Handles(tool)) { result = WinderTools.Run(app, tool, a); return true; }
            if (ModelTools.Handles(tool)) { result = ModelTools.Run(app, tool, a); return true; }
            if (DocTools.Handles(tool)) { result = DocTools.Run(app, tool, a); return true; }
            if (SheetTools.Handles(tool)) { result = SheetTools.Run(app, tool, a); return true; }
            if (ScriptTools.Handles(tool)) { result = ScriptTools.Run(app, tool, a); return true; }
            return false;
        }

        public static Document Doc(UIApplication app) =>
            app.ActiveUIDocument?.Document ?? throw new InvalidOperationException("Nenhum modelo aberto no Revit.");
    }
}
