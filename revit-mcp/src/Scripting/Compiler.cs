using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;

namespace RevitMcp.Scripting
{
    /// <summary>Só tipos simples atravessam a fronteira: string/string[] entram, byte[]/string saem.</summary>
    public static class Compiler
    {
        /// <returns>[0] = bytes da DLL (ou null), [1] = erros (ou null)</returns>
        public static object[] Compile(string source, string[] references)
        {
            var tree = CSharpSyntaxTree.ParseText(source, new CSharpParseOptions(LanguageVersion.Latest));
            var refs = references.Where(File.Exists).Select(r => (MetadataReference)MetadataReference.CreateFromFile(r));
            var comp = CSharpCompilation.Create("McpScript_" + Guid.NewGuid().ToString("N"), new[] { tree }, refs,
                new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary,
                    optimizationLevel: OptimizationLevel.Release, platform: Platform.X64,
                    nullableContextOptions: NullableContextOptions.Disable));
            using var ms = new MemoryStream();
            var r = comp.Emit(ms);
            if (!r.Success)
                return new object[] { null, string.Join("\n", r.Diagnostics.Where(d => d.Severity == DiagnosticSeverity.Error).Take(20).Select(d => d.ToString())) };
            return new object[] { ms.ToArray(), null };
        }
    }
}
