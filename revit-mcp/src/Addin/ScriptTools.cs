using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json;
using System.Text.Json.Serialization;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// executar_codigo: compila e roda um trecho C# dentro do Revit.
    /// O compilador (Roslyn) fica em 'scripting\' ao lado do add-in e é carregado isolado,
    /// para não conflitar com outras versões que o Revit/Dynamo já tenham carregado.
    /// </summary>
    internal static class ScriptTools
    {
        public static bool Handles(string tool) => tool == "executar_codigo";

        private const string Template = @"
using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Collections.Generic;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.DB.Structure;
using Autodesk.Revit.DB.Mechanical;
using Autodesk.Revit.DB.Plumbing;
using Autodesk.Revit.UI;
using Autodesk.Revit.UI.Selection;
__USINGS__
public static class McpScript
{
    const double FT = 0.3048;                        // 1 pé = 0,3048 m (API usa pés)
    static double m(double metros) => metros / FT;   // metros -> pés
    static double toM(double pes) => pes * FT;       // pés -> metros
    public static object Run(UIApplication app, UIDocument uidoc, Document doc, StringWriter log)
    {
__CODE__
    }
}";

        private static MethodInfo _compile;
        private static string _loadError;

        private static MethodInfo Compiler()
        {
            if (_compile != null) return _compile;
            if (_loadError != null) throw new InvalidOperationException(_loadError);
            try
            {
                string dir = Path.Combine(Path.GetDirectoryName(typeof(ScriptTools).Assembly.Location), "scripting");
                string dll = Path.Combine(dir, "RevitMcp.Scripting.dll");
                if (!File.Exists(dll)) throw new FileNotFoundException("Não achei " + dll + ". Rode o atualizar.bat de novo.");
                var alc = new FolderContext(dir);
                var asm = alc.LoadFromAssemblyPath(dll);
                _compile = asm.GetType("RevitMcp.Scripting.Compiler").GetMethod("Compile");
                return _compile;
            }
            catch (Exception ex)
            {
                _loadError = "executar_codigo indisponível neste PC: " + ex.Message;
                throw new InvalidOperationException(_loadError);
            }
        }

        private class FolderContext : AssemblyLoadContext
        {
            private readonly string _dir;
            public FolderContext(string dir) : base("RevitMcpScripting") { _dir = dir; }
            protected override Assembly Load(AssemblyName name)
            {
                string p = Path.Combine(_dir, name.Name + ".dll");
                return File.Exists(p) ? LoadFromAssemblyPath(p) : null; // o resto (System.*) vem do contexto padrão
            }
        }

        private static string[] References()
        {
            var refs = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            void Add(string path)
            {
                if (string.IsNullOrEmpty(path) || !File.Exists(path)) return;
                string n = Path.GetFileName(path);
                if (!refs.ContainsKey(n)) refs[n] = path;
            }
            if (AppContext.GetData("TRUSTED_PLATFORM_ASSEMBLIES") is string tpa)
                foreach (var p in tpa.Split(Path.PathSeparator))
                {
                    string n = Path.GetFileName(p);
                    if (n.StartsWith("System.", StringComparison.OrdinalIgnoreCase) || n == "mscorlib.dll" || n == "netstandard.dll"
                        || n.StartsWith("Microsoft.CSharp", StringComparison.OrdinalIgnoreCase) || n.StartsWith("Microsoft.Win32", StringComparison.OrdinalIgnoreCase))
                        Add(p);
                }
            Add(typeof(Document).Assembly.Location);
            Add(typeof(UIApplication).Assembly.Location);
            Add(typeof(object).Assembly.Location);
            return refs.Values.ToArray();
        }

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            var uidoc = app.ActiveUIDocument ?? throw new InvalidOperationException("Nenhum modelo aberto no Revit.");
            var doc = uidoc.Document;
            string code = U.Str(a, "code") ?? throw new ArgumentException("Informe 'code': corpo de um método C# que termina com 'return ...;'. Variáveis: app, uidoc, doc, log. Use m(1.20) para metros→pés e toM(x) para pés→metros.");
            bool useTxn = U.Bool(a, "transaction", true);
            bool dry = U.Bool(a, "dry_run");
            string name = U.Str(a, "name", "script");
            if (dry && !useTxn) throw new ArgumentException("dry_run só funciona com transaction=true.");

            string usings = string.Join("\n", U.StrList(a, "usings").Select(u => u.Trim().StartsWith("using") ? u.Trim().TrimEnd(';') + ";" : $"using {u.Trim().TrimEnd(';')};"));
            string src = Template.Replace("__USINGS__", usings).Replace("__CODE__", code);

            var res = (object[])Compiler().Invoke(null, new object[] { src, References() });
            if (res[0] == null)
                return new { compiled = false, errors = res[1], note = "Linhas contam a partir do template (o código começa ~na linha 23)." };

            var alc = new AssemblyLoadContext("McpScript_" + Guid.NewGuid().ToString("N"), isCollectible: true);
            try
            {
                var asm = alc.LoadFromStream(new MemoryStream((byte[])res[0]));
                var run = asm.GetType("McpScript").GetMethod("Run");
                var log = new StringWriter();

                object Exec()
                {
                    try { return run.Invoke(null, new object[] { app, uidoc, doc, log }); }
                    catch (TargetInvocationException tie) { throw tie.InnerException ?? tie; }
                }

                object result;
                List<string> warnings = new List<string>();
                bool rolled = false;
                if (useTxn) (result, warnings, rolled) = U.SafeTxn(doc, name, dry, Exec);
                else result = Exec();

                return new
                {
                    compiled = true,
                    dry_run = dry,
                    nada_foi_alterado = useTxn ? rolled : (bool?)null,
                    result = ToJson(result),
                    log = log.ToString(),
                    warnings = warnings.Distinct().Take(30).ToList()
                };
            }
            finally { alc.Unload(); }
        }

        private static readonly JsonSerializerOptions Opts = new JsonSerializerOptions
        {
            ReferenceHandler = ReferenceHandler.IgnoreCycles,
            MaxDepth = 6,
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
        };

        private static object ToJson(object o)
        {
            if (o == null) return null;
            if (o is ElementId id) return id.Value;
            if (o is Element e) return new { id = e.Id.Value, name = e.Name, category = e.Category?.Name };
            try { return JsonDocument.Parse(JsonSerializer.Serialize(o, Opts)).RootElement.Clone(); }
            catch { return o.ToString(); }
        }
    }
}
