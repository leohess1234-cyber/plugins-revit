using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Escada em leque (L ou U) criada como um único lance por esboço (StairsRun.CreateSketchedRun).
    /// Unidades: METROS. Sistema local: u = sentido de subida do 1º lance, v = lado para onde a escada vira.
    /// origin = canto externo do início do 1º lance (lado oposto à virada).
    /// </summary>
    internal static class WinderTools
    {
        private const double FtPerM = 1.0 / 0.3048;
        private static double Ft(double m) => m * FtPerM;
        private static double M(double ft) => Math.Round(ft * 0.3048, 4);
        private static double[] P(XYZ p) => new[] { M(p.X), M(p.Y) };

        public static bool Handles(string tool) => tool == "create_winder_stair";

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            var doc = app.ActiveUIDocument?.Document
                ?? throw new InvalidOperationException("Nenhum modelo aberto no Revit.");
            return Create(doc, a);
        }

        // ---------- helpers JSON ----------
        private static bool Has(JsonElement a, string n) =>
            a.ValueKind == JsonValueKind.Object && a.TryGetProperty(n, out var v) && v.ValueKind != JsonValueKind.Null;
        private static double Num(JsonElement a, string n, double def = 0) =>
            Has(a, n) && a.GetProperty(n).ValueKind == JsonValueKind.Number ? a.GetProperty(n).GetDouble() : def;
        private static string Str(JsonElement a, string n, string def = null) =>
            Has(a, n) && a.GetProperty(n).ValueKind == JsonValueKind.String ? a.GetProperty(n).GetString() : def;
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
            if (r.Length < 2) throw new ArgumentException($"'{n}' precisa de [x, y].");
            return r;
        }

        // ---------- geometria local (metros, 2D) ----------
        private struct V2 { public double U, W; public V2(double u, double w) { U = u; W = w; } }

        /// Interseção do raio pivot + t*(cos,sin) com o contorno externo (polilinha).
        private static V2 RayHit(V2 pv, double angDeg, List<V2> outer)
        {
            double a = angDeg * Math.PI / 180.0, du = Math.Cos(a), dw = Math.Sin(a);
            double best = double.MaxValue; V2 hit = default;
            for (int i = 0; i < outer.Count - 1; i++)
            {
                var p = outer[i]; var q = outer[i + 1];
                double eu = q.U - p.U, ew = q.W - p.W;
                double den = du * ew - dw * eu;
                if (Math.Abs(den) < 1e-12) continue;
                double t = ((p.U - pv.U) * ew - (p.W - pv.W) * eu) / den;
                double s = ((p.U - pv.U) * dw - (p.W - pv.W) * du) / den;
                if (t > 1e-9 && s >= -1e-9 && s <= 1 + 1e-9 && t < best) { best = t; hit = new V2(pv.U + t * du, pv.W + t * dw); }
            }
            if (best == double.MaxValue) throw new InvalidOperationException("Falha ao calcular os espelhos do leque.");
            return hit;
        }

        private class Geo
        {
            public List<V2> Outer = new(), Inner = new(), Path = new();
            public List<(V2 a, V2 b)> Risers = new();
            public V2 Pivot;
        }

        private static Geo BuildU(double W, double g, double D, int n1, int nw, int n2, double tr)
        {
            double L1 = n1 * tr, L2 = n2 * tr, T = 2 * W + g;
            var G = new Geo();
            G.Outer.AddRange(new[] { new V2(0, 0), new V2(L1 + D, 0), new V2(L1 + D, T), new V2(L1 - L2, T) });
            G.Inner.Add(new V2(0, W)); G.Inner.Add(new V2(L1, W));
            if (g > 1e-9) G.Inner.Add(new V2(L1, W + g));
            G.Inner.Add(new V2(L1 - L2, W + g));
            G.Pivot = new V2(L1, W + g / 2);
            for (int i = 0; i <= n1; i++) G.Risers.Add((new V2(i * tr, W), new V2(i * tr, 0)));
            for (int k = 1; k < nw; k++) G.Risers.Add((G.Pivot, RayHit(G.Pivot, -90 + 180.0 * k / nw, G.Outer)));
            for (int i = 0; i <= n2; i++) G.Risers.Add((new V2(L1 - i * tr, W + g), new V2(L1 - i * tr, T)));
            double mid = L1 + D / 2;
            G.Path.AddRange(new[] { new V2(0, W / 2), new V2(mid, W / 2), new V2(mid, W + g + W / 2), new V2(L1 - L2, W + g + W / 2) });
            return G;
        }

        private static Geo BuildL(double W, int n1, int nw, int n2, double tr)
        {
            double L1 = n1 * tr, L2 = n2 * tr;
            var G = new Geo();
            G.Outer.AddRange(new[] { new V2(0, 0), new V2(L1 + W, 0), new V2(L1 + W, W + L2) });
            G.Inner.AddRange(new[] { new V2(0, W), new V2(L1, W), new V2(L1, W + L2) });
            G.Pivot = new V2(L1, W);
            for (int i = 0; i <= n1; i++) G.Risers.Add((new V2(i * tr, W), new V2(i * tr, 0)));
            for (int k = 1; k < nw; k++) G.Risers.Add((G.Pivot, RayHit(G.Pivot, -90 + 90.0 * k / nw, G.Outer)));
            for (int i = 0; i <= n2; i++) G.Risers.Add((new V2(L1, W + i * tr), new V2(L1 + W, W + i * tr)));
            G.Path.AddRange(new[] { new V2(0, W / 2), new V2(L1 + W / 2, W / 2), new V2(L1 + W / 2, W + L2) });
            return G;
        }

        // ---------- create_winder_stair ----------
        private static object Create(Document doc, JsonElement a)
        {
            string shape = (Str(a, "shape", "U") ?? "U").Trim().ToUpperInvariant();
            if (shape != "U" && shape != "L") throw new ArgumentException("shape deve ser 'U' ou 'L'.");
            string turn = (Str(a, "turn", "left") ?? "left").Trim().ToLowerInvariant();
            bool left = turn == "left" || turn == "esquerda";
            if (!left && turn != "right" && turn != "direita") throw new ArgumentException("turn deve ser 'left' ou 'right'.");

            double W = Num(a, "width"), tr = Num(a, "tread"), g = Num(a, "gap", 0);
            int n1 = (int)Num(a, "straight_1"), nw = (int)Num(a, "winders"), n2 = (int)Num(a, "straight_2");
            if (W <= 0) throw new ArgumentException("Informe 'width' (largura do lance, m).");
            if (tr <= 0) throw new ArgumentException("Informe 'tread' (piso dos degraus retos, m).");
            if (n1 < 1 || n2 < 1 || nw < 2) throw new ArgumentException("Informe straight_1 ≥ 1, winders ≥ 2 e straight_2 ≥ 1 (número de pisos).");
            double D = shape == "U" ? Num(a, "winder_depth", W) : W;

            var geo = shape == "U" ? BuildU(W, g, D, n1, nw, n2, tr) : BuildL(W, n1, nw, n2, tr);
            int risers = geo.Risers.Count;          // linhas de espelho = nº de espelhos (começa e termina com espelho)
            int treads = n1 + nw + n2;

            var o = Arr(a, "origin");
            var d = Arr(a, "direction");
            var U = new XYZ(d[0], d[1], 0);
            if (U.GetLength() < 1e-9) throw new ArgumentException("direction nula.");
            U = U.Normalize();
            var V = left ? new XYZ(-U.Y, U.X, 0) : new XYZ(U.Y, -U.X, 0);
            var O = new XYZ(Ft(o[0]), Ft(o[1]), 0);
            XYZ ToW(V2 p, double z) => new XYZ(O.X, O.Y, z) + U * Ft(p.U) + V * Ft(p.W);

            // níveis
            var baseLevel = doc.GetElement(new ElementId(LongId(a, "base_level_id"))) as Level
                ?? throw new ArgumentException("base_level_id não é um nível.");
            var topLevel = doc.GetElement(new ElementId(LongId(a, "top_level_id"))) as Level
                ?? throw new ArgumentException("top_level_id não é um nível.");
            double hFt = topLevel.Elevation - baseLevel.Elevation;
            if (hFt <= 0) throw new ArgumentException("O nível superior precisa estar acima do nível base.");
            double riserH = M(hFt / risers);

            // piso do leque na linha de percurso (aprox.: distância entre os pontos médios dos espelhos consecutivos do leque)
            var winderTreadsAtPath = new List<double>();
            for (int i = n1; i < n1 + nw; i++)
            {
                var r0 = geo.Risers[i]; var r1 = geo.Risers[i + 1];
                double mu0 = (r0.a.U + r0.b.U) / 2, mw0 = (r0.a.W + r0.b.W) / 2, mu1 = (r1.a.U + r1.b.U) / 2, mw1 = (r1.a.W + r1.b.W) / 2;
                winderTreadsAtPath.Add(Math.Round(Math.Sqrt((mu1 - mu0) * (mu1 - mu0) + (mw1 - mw0) * (mw1 - mw0)), 3));
            }

            var preview = new
            {
                dry_run = Bool(a, "dry_run"),
                shape, turn = left ? "left" : "right",
                height = M(hFt), risers, treads, riser_height = riserH, tread = tr,
                check_2h_plus_b_cm = Math.Round(2 * riserH * 100 + tr * 100, 1),
                winder_tread_at_walkline_approx = winderTreadsAtPath,
                outer_boundary = geo.Outer.Select(p => P(ToW(p, 0))).ToList(),
                inner_boundary = geo.Inner.Select(p => P(ToW(p, 0))).ToList(),
                footprint_size = shape == "U"
                    ? new[] { Math.Round(n1 * tr + D, 3), Math.Round(2 * W + g, 3) }
                    : new[] { Math.Round(n1 * tr + W, 3), Math.Round(W + n2 * tr, 3) }
            };
            if (Bool(a, "dry_run")) return preview;

            ElementId typeId = null;
            if (Has(a, "type_id")) typeId = new ElementId(LongId(a, "type_id"));
            else if (Has(a, "like_stair_id"))
            {
                var e = doc.GetElement(new ElementId(LongId(a, "like_stair_id")));
                var s0 = e as Stairs ?? (e as StairsRun)?.GetStairs() ?? (e as StairsLanding)?.GetStairs()
                    ?? throw new ArgumentException("like_stair_id não é uma escada por componente.");
                typeId = s0.GetTypeId();
            }

            List<Curve> Poly(List<V2> pts, double z)
            {
                var c = new List<Curve>();
                for (int i = 0; i < pts.Count - 1; i++) c.Add(Line.CreateBound(ToW(pts[i], z), ToW(pts[i + 1], z)));
                return c;
            }

            var messages = new List<string>();
            ElementId stairsId; StairsRun run = null;
            using (var scope = new StairsEditScope(doc, "Claude MCP: escada em leque"))
            {
                stairsId = scope.Start(baseLevel.Id, topLevel.Id);
                using (var t = new Transaction(doc, "Claude MCP: lance em leque"))
                {
                    t.Start();
                    var stairs = (Stairs)doc.GetElement(stairsId);
                    if (typeId != null && typeId != ElementId.InvalidElementId) stairs.ChangeTypeId(typeId);
                    stairs.DesiredRisersNumber = risers;
                    try { stairs.ActualTreadDepth = Ft(tr); } catch { }

                    Exception first = null;
                    foreach (double z in new[] { 0.0, baseLevel.ProjectElevation })
                    {
                        try
                        {
                            var boundary = Poly(geo.Outer, z); boundary.AddRange(Poly(geo.Inner, z));
                            var riserCurves = geo.Risers.Select(r => (Curve)Line.CreateBound(ToW(r.a, z), ToW(r.b, z))).ToList();
                            var path = Poly(geo.Path, z);
                            run = StairsRun.CreateSketchedRun(doc, stairsId, 0, boundary, riserCurves, path);
                            if (z != 0) messages.Add("Lance criado com cota absoluta do esboço.");
                            break;
                        }
                        catch (Exception ex) { first ??= ex; }
                    }
                    if (run == null) throw new InvalidOperationException("O Revit recusou o esboço do lance: " + first?.Message
                        + (g <= 1e-9 && shape == "U" ? " (dica: tente gap > 0, ex.: 0.10, espaço/parede entre os lances)" : ""));
                    t.Commit();
                }
                try { scope.Commit(new CollectWarnings(messages)); }
                catch (Exception ex) { throw new InvalidOperationException("O Revit não aceitou a escada: " + ex.Message + " | " + string.Join(" | ", messages)); }
            }

            var created = doc.GetElement(stairsId) as Stairs
                ?? throw new InvalidOperationException("A escada não foi criada: " + string.Join(" | ", messages));
            return new
            {
                stairs_id = stairsId.Value,
                run_id = run?.Id.Value,
                type = doc.GetElement(created.GetTypeId())?.Name,
                risers_expected = risers,
                risers_actual = created.ActualRisersNumber,
                riser_height = M(created.ActualRiserHeight),
                warnings = messages,
                preview,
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
