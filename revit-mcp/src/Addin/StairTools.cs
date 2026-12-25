using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Ferramentas de escada por componente (lances + patamares). Unidades: METROS.
    /// Elevações de lances/patamares são relativas ao nível base da escada.
    /// </summary>
    internal static class StairTools
    {
        private const double FtPerM = 1.0 / 0.3048;
        private static double Ft(double m) => m * FtPerM;
        private static double M(double ft) => Math.Round(ft * 0.3048, 4);
        private static double[] P(XYZ p) => new[] { M(p.X), M(p.Y), M(p.Z) };

        private static readonly HashSet<string> Names = new HashSet<string>(StringComparer.Ordinal)
        { "get_stair_runs", "create_stair", "get_location" };

        public static bool Handles(string tool) => tool != null && Names.Contains(tool);

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            var doc = app.ActiveUIDocument?.Document
                ?? throw new InvalidOperationException("Nenhum modelo aberto no Revit.");
            switch (tool)
            {
                case "get_stair_runs": return GetStairRuns(doc, a);
                case "create_stair": return CreateStair(doc, a);
                case "get_location": return GetLocation(doc, a);
                default: throw new ArgumentException($"Ferramenta de escada desconhecida: {tool}");
            }
        }

        // ---------- helpers JSON ----------

        private static bool Has(JsonElement a, string n) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(n, out var v) && v.ValueKind != JsonValueKind.Null;

        private static double Num(JsonElement a, string n, double def = 0) =>
            Has(a, n) && a.GetProperty(n).ValueKind == JsonValueKind.Number ? a.GetProperty(n).GetDouble() : def;

        private static string Str(JsonElement a, string n, string def = null) =>
            Has(a, n) ? (a.GetProperty(n).ValueKind == JsonValueKind.String ? a.GetProperty(n).GetString() : a.GetProperty(n).ToString()) : def;

        private static bool Bool(JsonElement a, string n, bool def = false) =>
            Has(a, n) && (a.GetProperty(n).ValueKind == JsonValueKind.True || a.GetProperty(n).ValueKind == JsonValueKind.False)
                ? a.GetProperty(n).GetBoolean() : def;

        private static long LongId(JsonElement a, string n)
        {
            if (Has(a, n))
            {
                var v = a.GetProperty(n);
                if (v.ValueKind == JsonValueKind.Number) return v.GetInt64();
                if (v.ValueKind == JsonValueKind.String && long.TryParse(v.GetString(), out var l)) return l;
            }
            throw new ArgumentException($"Parâmetro obrigatório ausente: {n}");
        }

        private static double[] Arr(JsonElement a, string n)
        {
            if (!Has(a, n) || a.GetProperty(n).ValueKind != JsonValueKind.Array)
                throw new ArgumentException($"Parâmetro '{n}' deve ser uma lista [x, y] em metros.");
            var r = a.GetProperty(n).EnumerateArray().Select(x => x.GetDouble()).ToArray();
            if (r.Length < 2) throw new ArgumentException($"'{n}' precisa de pelo menos [x, y].");
            return r;
        }

        private static object Curves(IEnumerable<Curve> loop) =>
            loop.Select(c => new { start = P(c.GetEndPoint(0)), end = P(c.GetEndPoint(1)), kind = c.GetType().Name }).ToList();

        // ---------- get_location ----------

        private static object GetLocation(Document doc, JsonElement a)
        {
            if (!Has(a, "element_ids") || a.GetProperty("element_ids").ValueKind != JsonValueKind.Array)
                throw new ArgumentException("Informe 'element_ids' (lista).");
            var list = new List<object>();
            foreach (var x in a.GetProperty("element_ids").EnumerateArray())
            {
                long id = x.ValueKind == JsonValueKind.Number ? x.GetInt64() : long.Parse(x.GetString());
                var e = doc.GetElement(new ElementId(id));
                if (e == null) { list.Add(new { id, error = "não encontrado" }); continue; }
                Curve c = (e as CurveElement)?.GeometryCurve ?? (e.Location as LocationCurve)?.Curve;
                if (c != null)
                {
                    list.Add(new
                    {
                        id,
                        category = e.Category?.Name,
                        kind = c.GetType().Name,
                        start = P(c.GetEndPoint(0)),
                        end = P(c.GetEndPoint(1)),
                        length = M(c.Length),
                        center = c is Arc arc ? P(arc.Center) : null
                    });
                }
                else if (e.Location is LocationPoint lp)
                {
                    double rot = 0;
                    try { rot = Math.Round(lp.Rotation * 180.0 / Math.PI, 4); } catch { }
                    list.Add(new { id, category = e.Category?.Name, point = P(lp.Point), rotation_deg = rot });
                }
                else list.Add(new { id, category = e.Category?.Name, error = "sem localização (use get_bounding_box)" });
            }
            return list;
        }

        // ---------- get_stair_runs ----------

        private static Stairs ResolveStairs(Document doc, long id)
        {
            var e = doc.GetElement(new ElementId(id)) ?? throw new ArgumentException($"Elemento {id} não encontrado.");
            if (e is Stairs s) return s;
            if (e is StairsRun r) return r.GetStairs();
            if (e is StairsLanding l) return l.GetStairs();
            throw new ArgumentException($"Elemento {id} não é uma escada por componente (nem lance/patamar dela).");
        }

        private static object GetStairRuns(Document doc, JsonElement a)
        {
            var s = ResolveStairs(doc, LongId(a, "element_id"));
            var baseLv = s.get_Parameter(BuiltInParameter.STAIRS_BASE_LEVEL_PARAM)?.AsElementId();
            var topLv = s.get_Parameter(BuiltInParameter.STAIRS_TOP_LEVEL_PARAM)?.AsElementId();

            var runs = s.GetStairsRuns().Select(id => doc.GetElement(id) as StairsRun).Where(r => r != null)
                .OrderBy(r => r.BaseElevation)
                .Select(r => new
                {
                    id = r.Id.Value,
                    style = r.StairsRunStyle.ToString(),
                    width = M(r.ActualRunWidth),
                    risers = r.ActualRisersNumber,
                    treads = r.ActualTreadsNumber,
                    base_elevation = M(r.BaseElevation),
                    top_elevation = M(r.TopElevation),
                    begins_with_riser = r.BeginsWithRiser,
                    ends_with_riser = r.EndsWithRiser,
                    justification = r.LocationLineJustification.ToString(),
                    path = Curves(r.GetStairsPath()),
                    footprint = Curves(r.GetFootprintBoundary())
                }).ToList();

            var landings = s.GetStairsLandings().Select(id => doc.GetElement(id) as StairsLanding).Where(l => l != null)
                .OrderBy(l => l.BaseElevation)
                .Select(l => new
                {
                    id = l.Id.Value,
                    automatic = l.IsAutomaticLanding,
                    base_elevation = M(l.BaseElevation),
                    thickness = M(l.Thickness),
                    footprint = Curves(l.GetFootprintBoundary())
                }).ToList();

            return new
            {
                stairs_id = s.Id.Value,
                type = doc.GetElement(s.GetTypeId())?.Name,
                type_id = s.GetTypeId().Value,
                base_level = baseLv != null ? doc.GetElement(baseLv)?.Name : null,
                top_level = topLv != null ? doc.GetElement(topLv)?.Name : null,
                base_elevation = M(s.BaseElevation),
                top_elevation = M(s.TopElevation),
                risers_actual = s.ActualRisersNumber,
                risers_desired = s.DesiredRisersNumber,
                riser_height = M(s.ActualRiserHeight),
                tread_depth = M(s.ActualTreadDepth),
                note = "Coordenadas em metros (coordenadas internas do modelo). Elevações de lances/patamares relativas ao nível base da escada.",
                runs,
                landings
            };
        }

        // ---------- create_stair ----------

        private class RunSpec
        {
            public XYZ Start, End;
            public int Risers;
            public double Width;
            public StairsRunJustification Just;
            public double BaseZ; // ft, relativo
        }

        private static StairsRunJustification ParseJust(string s)
        {
            if (string.IsNullOrWhiteSpace(s)) return StairsRunJustification.Center;
            switch (s.Trim().ToLowerInvariant())
            {
                case "left": case "esquerda": return StairsRunJustification.Left;
                case "right": case "direita": return StairsRunJustification.Right;
                case "center": case "centro": return StairsRunJustification.Center;
                default:
                    if (Enum.TryParse<StairsRunJustification>(s, true, out var j)) return j;
                    throw new ArgumentException($"justification inválida: {s} (use left, center ou right).");
            }
        }

        private static object CreateStair(Document doc, JsonElement a)
        {
            var baseLevel = doc.GetElement(new ElementId(LongId(a, "base_level_id"))) as Level
                ?? throw new ArgumentException("base_level_id não é um nível.");
            var topLevel = doc.GetElement(new ElementId(LongId(a, "top_level_id"))) as Level
                ?? throw new ArgumentException("top_level_id não é um nível.");
            double heightFt = topLevel.Elevation - baseLevel.Elevation;
            if (heightFt <= 0) throw new ArgumentException("O nível superior precisa estar acima do nível base.");

            ElementId typeId = null;
            if (Has(a, "type_id")) typeId = new ElementId(LongId(a, "type_id"));
            else if (Has(a, "like_stair_id")) typeId = ResolveStairs(doc, LongId(a, "like_stair_id")).GetTypeId();

            int total = (int)Num(a, "risers");
            double tread = Num(a, "tread");
            if (total <= 0) throw new ArgumentException("Informe 'risers' (número total de espelhos).");
            if (tread <= 0) throw new ArgumentException("Informe 'tread' (profundidade do piso, em metros).");
            double hFt = heightFt / total;
            double treadFt = Ft(tread);

            if (!Has(a, "runs") || a.GetProperty("runs").ValueKind != JsonValueKind.Array)
                throw new ArgumentException("Informe 'runs': lista de lances.");

            var specs = new List<RunSpec>();
            double z = 0;
            foreach (var r in a.GetProperty("runs").EnumerateArray())
            {
                var st = Arr(r, "start");
                int n = (int)Num(r, "risers");
                if (n <= 0) throw new ArgumentException("Cada lance precisa de 'risers'.");
                XYZ start = new XYZ(Ft(st[0]), Ft(st[1]), z), end;
                if (Has(r, "end"))
                {
                    var en = Arr(r, "end");
                    end = new XYZ(Ft(en[0]), Ft(en[1]), z);
                }
                else
                {
                    var d = Arr(r, "direction");
                    var dir = new XYZ(d[0], d[1], 0);
                    if (dir.GetLength() < 1e-9) throw new ArgumentException("direction nula.");
                    dir = dir.Normalize();
                    double len = Has(r, "length") ? Ft(Num(r, "length")) : (n - 1) * treadFt;
                    end = start + dir * len;
                }
                specs.Add(new RunSpec { Start = start, End = end, Risers = n, Width = Num(r, "width"), Just = ParseJust(Str(r, "justification")), BaseZ = z });
                z += n * hFt;
            }
            int sum = specs.Sum(s => s.Risers);
            if (sum != total) throw new ArgumentException($"A soma dos espelhos dos lances ({sum}) é diferente de 'risers' ({total}).");

            object preview = specs.Select((s, i) => new
            {
                run = i + 1,
                risers = s.Risers,
                start = P(s.Start),
                end = P(s.End),
                length = M(s.Start.DistanceTo(s.End)),
                base_elevation_rel = M(s.BaseZ),
                width = s.Width,
                justification = s.Just.ToString()
            }).ToList();

            if (Bool(a, "dry_run"))
                return new { dry_run = true, height = M(heightFt), riser_height = M(hFt), tread, check_2h_plus_b_cm = Math.Round(2 * M(hFt) * 100 + tread * 100, 1), runs = preview };

            bool autoLandings = !Has(a, "landings") || (a.GetProperty("landings").ValueKind == JsonValueKind.String && a.GetProperty("landings").GetString() == "auto");
            var messages = new List<string>();
            ElementId stairsId;
            var runIds = new List<ElementId>();
            var landingIds = new List<ElementId>();

            using (var scope = new StairsEditScope(doc, "Claude MCP: criar escada"))
            {
                stairsId = scope.Start(baseLevel.Id, topLevel.Id);
                using (var t = new Transaction(doc, "Claude MCP: lances e patamares"))
                {
                    t.Start();
                    var stairs = (Stairs)doc.GetElement(stairsId);
                    if (typeId != null && typeId != ElementId.InvalidElementId) stairs.ChangeTypeId(typeId);
                    stairs.DesiredRisersNumber = total;
                    stairs.ActualTreadDepth = treadFt;

                    foreach (var s in specs)
                    {
                        StairsRun run;
                        try { run = StairsRun.CreateStraightRun(doc, stairsId, Line.CreateBound(s.Start, s.End), s.Just); }
                        catch (Autodesk.Revit.Exceptions.ArgumentException)
                        {
                            // Alguns casos exigem o caminho na cota absoluta (coordenadas internas) em vez da relativa ao nível base.
                            var dz = new XYZ(0, 0, baseLevel.ProjectElevation);
                            run = StairsRun.CreateStraightRun(doc, stairsId, Line.CreateBound(s.Start + dz, s.End + dz), s.Just);
                            messages.Add($"Lance {runIds.Count + 1}: criado com cota absoluta do caminho.");
                        }
                        if (s.Width > 0) run.ActualRunWidth = Ft(s.Width);
                        runIds.Add(run.Id);
                    }

                    if (autoLandings)
                    {
                        for (int i = 0; i < runIds.Count - 1; i++)
                        {
                            if (StairsLanding.CanCreateAutomaticLanding(doc, runIds[i], runIds[i + 1]))
                                landingIds.AddRange(StairsLanding.CreateAutomaticLanding(doc, runIds[i], runIds[i + 1]));
                            else messages.Add($"Não foi possível criar patamar automático entre o lance {i + 1} e o {i + 2}.");
                        }
                    }
                    else if (a.GetProperty("landings").ValueKind == JsonValueKind.Array)
                    {
                        foreach (var l in a.GetProperty("landings").EnumerateArray())
                        {
                            int after = (int)Num(l, "after_run");
                            if (after < 1 || after > specs.Count) throw new ArgumentException("Patamar: 'after_run' deve indicar o lance (1..N) que termina nele.");
                            double lz = specs[after - 1].BaseZ + specs[after - 1].Risers * hFt;
                            var pts = l.GetProperty("points").EnumerateArray()
                                .Select(p => p.EnumerateArray().Select(x => x.GetDouble()).ToArray())
                                .Select(p => new XYZ(Ft(p[0]), Ft(p[1]), lz)).ToList();
                            var loop = new CurveLoop();
                            for (int i = 0; i < pts.Count; i++) loop.Append(Line.CreateBound(pts[i], pts[(i + 1) % pts.Count]));
                            landingIds.Add(StairsLanding.CreateSketchedLanding(doc, stairsId, loop, lz).Id);
                        }
                    }
                    t.Commit();
                }
                try { scope.Commit(new CollectWarnings(messages)); }
                catch (Exception ex)
                {
                    throw new InvalidOperationException("O Revit não aceitou a escada: " + ex.Message + " | " + string.Join(" | ", messages));
                }
            }

            var created = doc.GetElement(stairsId) as Stairs
                ?? throw new InvalidOperationException("A escada não foi criada: " + string.Join(" | ", messages));
            return new
            {
                stairs_id = stairsId.Value,
                type = doc.GetElement(created.GetTypeId())?.Name,
                risers_actual = created.ActualRisersNumber,
                risers_desired = created.DesiredRisersNumber,
                riser_height = M(created.ActualRiserHeight),
                tread_depth = M(created.ActualTreadDepth),
                runs = runIds.Select(id => doc.GetElement(id) as StairsRun).Where(r => r != null)
                    .Select(r => new { id = r.Id.Value, risers = r.ActualRisersNumber, width = M(r.ActualRunWidth), base_elevation = M(r.BaseElevation) }).ToList(),
                landings = landingIds.Select(i => i.Value).ToList(),
                warnings = messages,
                note = "Desfazível com Ctrl+Z no Revit."
            };
        }

        private class CollectWarnings : IFailuresPreprocessor
        {
            private readonly List<string> _msgs;
            public CollectWarnings(List<string> msgs) { _msgs = msgs; }
            public FailureProcessingResult PreprocessFailures(FailuresAccessor fa)
            {
                foreach (var f in fa.GetFailureMessages())
                {
                    if (f.GetSeverity() == FailureSeverity.Warning) { _msgs.Add("Aviso: " + f.GetDescriptionText()); fa.DeleteWarning(f); }
                    else _msgs.Add("Erro: " + f.GetDescriptionText());
                }
                return FailureProcessingResult.Continue;
            }
        }
    }
}
