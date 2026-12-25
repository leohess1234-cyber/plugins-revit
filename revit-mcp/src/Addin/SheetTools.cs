using System.Text.Json;
using Autodesk.Revit.DB;
using Autodesk.Revit.DB.Architecture;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Documentação do executivo (nov/2026): recursos do arquivo, criação de folhas e vistas,
    /// configuração de vistas, viewports nas folhas, etiquetas em lote, carregar/copiar famílias.
    /// Unidades: METROS (modelo) e METROS na folha (coordenadas da prancha). Todas as que alteram têm dry_run.
    /// </summary>
    internal static class SheetTools
    {
        private static readonly HashSet<string> Names = new HashSet<string>
        {
            "doc_resources", "sheet_layout", "create_sheets", "create_views", "set_views",
            "place_views", "set_viewports", "tag_elements", "load_family_file", "copy_from_document"
        };
        public static bool Handles(string tool) => Names.Contains(tool);

        public static object Run(UIApplication app, string tool, JsonElement a)
        {
            var doc = Extra.Doc(app);
            switch (tool)
            {
                case "doc_resources": return Resources(app, doc, a);
                case "sheet_layout": return SheetLayout(doc, a);
                case "create_sheets": return CreateSheets(doc, a);
                case "create_views": return CreateViews(doc, a);
                case "set_views": return SetViews(doc, a);
                case "place_views": return PlaceViews(doc, a);
                case "set_viewports": return SetViewports(doc, a);
                case "tag_elements": return TagElements(doc, a);
                case "load_family_file": return LoadFamilyFile(doc, a);
                case "copy_from_document": return CopyFromDocument(app, doc, a);
                default: throw new ArgumentException(tool);
            }
        }

        // ================= resolvedores =================

        private static string FamType(Element t) =>
            t is ElementType et ? (string.IsNullOrEmpty(et.FamilyName) ? et.Name : et.FamilyName + ":" + et.Name) : t?.Name;

        /// <summary>Casa "Família:Tipo", "Tipo" ou id numérico numa lista de tipos.</summary>
        private static T MatchType<T>(IEnumerable<T> cands, string key, string what) where T : Element
        {
            if (string.IsNullOrWhiteSpace(key)) return null;
            var list = cands.ToList();
            if (long.TryParse(key.Trim(), out var id))
                return list.FirstOrDefault(c => c.Id.Value == id) ?? throw new ArgumentException($"{what}: id {id} não encontrado.");
            string k = key.Trim();
            var hit = list.FirstOrDefault(c => string.Equals(FamType(c), k, StringComparison.OrdinalIgnoreCase))
                   ?? list.FirstOrDefault(c => string.Equals(FamType(c)?.Replace(" ", ""), k.Replace(" ", ""), StringComparison.OrdinalIgnoreCase))
                   ?? list.FirstOrDefault(c => string.Equals(c.Name, k, StringComparison.OrdinalIgnoreCase));
            if (hit == null)
                throw new ArgumentException($"{what} '{k}' não encontrado. Opções: " + string.Join(" | ", list.Take(40).Select(FamType)));
            return hit;
        }

        private static FamilySymbol TitleBlock(Document doc, string key) =>
            MatchType(new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_TitleBlocks)
                .WhereElementIsElementType().Cast<FamilySymbol>(), key, "Carimbo");

        private static View Template(Document doc, string key)
        {
            if (string.IsNullOrWhiteSpace(key)) return null;
            var all = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>().Where(v => v.IsTemplate).ToList();
            if (long.TryParse(key, out var id)) return all.FirstOrDefault(v => v.Id.Value == id) ?? throw new ArgumentException($"Modelo de vista {id} não encontrado.");
            return all.FirstOrDefault(v => string.Equals(v.Name, key, StringComparison.OrdinalIgnoreCase))
                ?? throw new ArgumentException($"Modelo de vista '{key}' não encontrado. Use doc_resources (view_templates).");
        }

        private static ViewFamilyType Vft(Document doc, ViewFamily fam, string key)
        {
            var all = new FilteredElementCollector(doc).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>()
                .Where(v => v.ViewFamily == fam).ToList();
            if (all.Count == 0) throw new ArgumentException($"Nenhum tipo de vista {fam} no arquivo.");
            if (string.IsNullOrWhiteSpace(key)) return all[0];
            return MatchType(all, key, $"Tipo de vista ({fam})");
        }

        private static Level LevelByKey(Document doc, string key)
        {
            var levels = new FilteredElementCollector(doc).OfClass(typeof(Level)).Cast<Level>().ToList();
            if (long.TryParse(key, out var id)) return levels.FirstOrDefault(l => l.Id.Value == id) ?? throw new ArgumentException($"Nível {id} não encontrado.");
            return levels.FirstOrDefault(l => string.Equals(l.Name, key, StringComparison.OrdinalIgnoreCase))
                ?? throw new ArgumentException($"Nível '{key}' não encontrado. Níveis: " + string.Join(" | ", levels.OrderBy(l => l.Elevation).Select(l => l.Name)));
        }

        private static View ViewByKey(Document doc, string key)
        {
            if (long.TryParse(key, out var id)) return doc.GetElement(new ElementId(id)) as View ?? throw new ArgumentException($"{id} não é uma vista.");
            var all = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>().Where(v => !v.IsTemplate).ToList();
            var hits = all.Where(v => string.Equals(v.Name, key, StringComparison.OrdinalIgnoreCase)).ToList();
            if (hits.Count == 1) return hits[0];
            if (hits.Count > 1) throw new ArgumentException($"Há {hits.Count} vistas chamadas '{key}' (tipos: {string.Join(", ", hits.Select(h => h.ViewType + "#" + h.Id.Value))}). Use o id.");
            throw new ArgumentException($"Vista '{key}' não encontrada.");
        }

        private static string KeyOf(JsonElement a, string n) => U.Str(a, n);

        private static string TplName(Document doc, View v) =>
            v.ViewTemplateId == ElementId.InvalidElementId ? null : doc.GetElement(v.ViewTemplateId)?.Name;

        private static double[] P2(XYZ p) => new[] { U.M(p.X), U.M(p.Y) };

        private static object Res(bool dry, bool rolled, object items, List<string> warnings, object extra = null) =>
            new { dry_run = dry, nada_foi_alterado = rolled, itens = items, warnings = warnings.Count > 0 ? warnings.Distinct().Take(30).ToList() : null, resumo = extra };

        // ================= leitura =================

        private static object Resources(UIApplication app, Document active, JsonElement a)
        {
            var doc = active;
            string src = U.Str(a, "document");
            if (src != null)
            {
                doc = app.Application.Documents.Cast<Document>().FirstOrDefault(d => string.Equals(d.Title, src, StringComparison.OrdinalIgnoreCase)
                        || d.Title.IndexOf(src, StringComparison.OrdinalIgnoreCase) >= 0)
                    ?? throw new ArgumentException("Documento aberto não encontrado. Abertos: " + string.Join(" | ", app.Application.Documents.Cast<Document>().Select(d => d.Title)));
            }
            var what = U.StrList(a, "what").Select(s => s.ToLowerInvariant()).ToHashSet();
            bool all = what.Count == 0;
            string has = U.Str(a, "contains");
            bool Ok(string s) => has == null || (s ?? "").IndexOf(has, StringComparison.OrdinalIgnoreCase) >= 0;
            var r = new Dictionary<string, object> { ["document"] = doc.Title };

            if (all || what.Contains("open_documents"))
                r["open_documents"] = app.Application.Documents.Cast<Document>().Select(d => new { d.Title, is_family = d.IsFamilyDocument, is_link = d.IsLinked }).ToList();
            if (all || what.Contains("titleblocks"))
                r["titleblocks"] = new FilteredElementCollector(doc).OfCategory(BuiltInCategory.OST_TitleBlocks).WhereElementIsElementType()
                    .Cast<FamilySymbol>().Where(f => Ok(FamType(f))).Select(f => new { id = f.Id.Value, name = FamType(f) }).ToList();
            if (all || what.Contains("view_templates"))
                r["view_templates"] = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>().Where(v => v.IsTemplate && Ok(v.Name))
                    .OrderBy(v => v.Name).Select(v => new { id = v.Id.Value, name = v.Name, view_type = v.ViewType.ToString() }).ToList();
            if (all || what.Contains("view_types"))
                r["view_types"] = new FilteredElementCollector(doc).OfClass(typeof(ViewFamilyType)).Cast<ViewFamilyType>()
                    .Where(v => v.ViewFamily is ViewFamily.FloorPlan or ViewFamily.CeilingPlan or ViewFamily.Section or ViewFamily.Elevation or ViewFamily.Detail or ViewFamily.ThreeDimensional or ViewFamily.AreaPlan or ViewFamily.Drafting or ViewFamily.Legend)
                    .Where(v => Ok(v.Name)).Select(v => new
                    {
                        id = v.Id.Value, family = v.ViewFamily.ToString(), name = v.Name,
                        default_template = v.DefaultTemplateId == ElementId.InvalidElementId ? null : doc.GetElement(v.DefaultTemplateId)?.Name
                    }).ToList();
            if (all || what.Contains("viewport_types"))
            {
                var vp = new FilteredElementCollector(doc).OfClass(typeof(Viewport)).FirstElement() as Viewport;
                IEnumerable<ElementId> ids = vp != null ? vp.GetValidTypes() : new List<ElementId>();
                r["viewport_types"] = ids.Select(i => doc.GetElement(i)).Where(t => t != null && Ok(t.Name)).Select(t => new { id = t.Id.Value, name = t.Name }).ToList();
                if (vp == null) r["viewport_types_note"] = "Nenhum viewport no arquivo ainda: tipos só aparecem depois de colocar a 1ª vista.";
            }
            if (all || what.Contains("tag_types"))
            {
                var tagCats = new HashSet<long>();
                foreach (Category c in doc.Settings.Categories)
                    if (c.CategoryType == CategoryType.Annotation && c.IsTagCategory) tagCats.Add(c.Id.Value);
                r["tag_types"] = new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>()
                    .Where(f => f.Category != null && tagCats.Contains(f.Category.Id.Value) && Ok(FamType(f) + " " + f.Category.Name))
                    .GroupBy(f => f.Category.Name).ToDictionary(g => g.Key, g => g.Select(f => new { id = f.Id.Value, name = FamType(f) }).ToList());
            }
            if (all || what.Contains("schedules"))
                r["schedules"] = new FilteredElementCollector(doc).OfClass(typeof(ViewSchedule)).Cast<ViewSchedule>()
                    .Where(v => !v.IsTemplate && !v.IsTitleblockRevisionSchedule && !v.IsInternalKeynoteSchedule && Ok(v.Name))
                    .OrderBy(v => v.Name).Select(v => new { id = v.Id.Value, name = v.Name, template = TplName(doc, v) }).ToList();
            if (all || what.Contains("legends"))
                r["legends"] = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>().Where(v => !v.IsTemplate && v.ViewType == ViewType.Legend && Ok(v.Name))
                    .Select(v => new { id = v.Id.Value, name = v.Name }).ToList();
            if (what.Contains("views"))
            {
                var onSheet = new Dictionary<long, string>();
                foreach (var s in new FilteredElementCollector(doc).OfClass(typeof(ViewSheet)).Cast<ViewSheet>())
                    foreach (var vid in s.GetAllPlacedViews()) onSheet[vid.Value] = s.SheetNumber;
                r["views"] = new FilteredElementCollector(doc).OfClass(typeof(View)).Cast<View>()
                    .Where(v => !v.IsTemplate && v.ViewType is not (ViewType.DrawingSheet or ViewType.ProjectBrowser or ViewType.SystemBrowser or ViewType.Internal or ViewType.Schedule) && Ok(v.Name))
                    .OrderBy(v => v.ViewType.ToString()).ThenBy(v => v.Name)
                    .Select(v => new
                    {
                        id = v.Id.Value, name = v.Name, type = v.ViewType.ToString(), scale = v.Scale,
                        level = (v as ViewPlan)?.GenLevel?.Name, template = TplName(doc, v),
                        sheet = onSheet.TryGetValue(v.Id.Value, out var sn) ? sn : null,
                        dependent_of = v.GetPrimaryViewId() == ElementId.InvalidElementId ? null : doc.GetElement(v.GetPrimaryViewId())?.Name
                    }).ToList();
            }
            return r;
        }

        private static object SheetLayout(Document doc, JsonElement a)
        {
            var ids = U.Ids(a, "sheet_ids", false);
            string has = U.Str(a, "contains");
            var sheets = new FilteredElementCollector(doc).OfClass(typeof(ViewSheet)).Cast<ViewSheet>().Where(s => !s.IsTemplate)
                .Where(s => ids == null || ids.Contains(s.Id))
                .Where(s => has == null || (s.SheetNumber + " " + s.Name).IndexOf(has, StringComparison.OrdinalIgnoreCase) >= 0)
                .OrderBy(s => s.SheetNumber).ToList();
            return sheets.Select(s =>
            {
                var tb = new FilteredElementCollector(doc, s.Id).OfCategory(BuiltInCategory.OST_TitleBlocks).FirstElement() as FamilyInstance;
                var bb = tb?.get_BoundingBox(s);
                return new
                {
                    sheet_id = s.Id.Value, number = s.SheetNumber, name = s.Name,
                    titleblock = tb == null ? null : new { id = tb.Id.Value, type = FamType(tb.Symbol), min = bb == null ? null : P2(bb.Min), max = bb == null ? null : P2(bb.Max) },
                    viewports = s.GetAllViewports().Select(i => doc.GetElement(i) as Viewport).Where(v => v != null).Select(vp =>
                    {
                        var v = doc.GetElement(vp.ViewId) as View;
                        var o = vp.GetBoxOutline();
                        return new
                        {
                            viewport_id = vp.Id.Value, view_id = v.Id.Value, view = v.Name, view_type = v.ViewType.ToString(), scale = v.Scale,
                            viewport_type = doc.GetElement(vp.GetTypeId())?.Name, template = TplName(doc, v),
                            center = P2(vp.GetBoxCenter()), size = new[] { U.M(o.MaximumPoint.X - o.MinimumPoint.X), U.M(o.MaximumPoint.Y - o.MinimumPoint.Y) }
                        };
                    }).ToList(),
                    schedules = new FilteredElementCollector(doc, s.Id).OfClass(typeof(ScheduleSheetInstance)).Cast<ScheduleSheetInstance>()
                        .Where(x => !x.IsTitleblockRevisionSchedule)
                        .Select(x =>
                        {
                            var b = x.get_BoundingBox(s);
                            return new { instance_id = x.Id.Value, schedule_id = x.ScheduleId.Value, schedule = doc.GetElement(x.ScheduleId)?.Name, point = P2(x.Point), min = b == null ? null : P2(b.Min), max = b == null ? null : P2(b.Max) };
                        }).ToList()
                };
            }).ToList();
        }

        // ================= folhas =================

        private static object CreateSheets(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            string defTb = U.Str(a, "titleblock");
            if (!U.Has(a, "sheets")) throw new ArgumentException("Informe sheets=[{number, name, titleblock?, params?}].");
            var existing = new FilteredElementCollector(doc).OfClass(typeof(ViewSheet)).Cast<ViewSheet>().Select(s => s.SheetNumber).ToHashSet(StringComparer.OrdinalIgnoreCase);
            var specs = a.GetProperty("sheets").EnumerateArray().ToList();
            // resolve antes da transação (erros de nome aparecem sem mexer em nada)
            var tbs = specs.Select(sp => TitleBlock(doc, U.Str(sp, "titleblock") ?? defTb ?? throw new ArgumentException("Informe titleblock (geral ou por folha)."))).ToList();

            var (rows, warnings, rolled) = U.SafeTxn(doc, "criar folhas", dry, () =>
            {
                var res = new List<object>();
                for (int i = 0; i < specs.Count; i++)
                {
                    var sp = specs[i];
                    string number = U.Str(sp, "number"), name = U.Str(sp, "name");
                    if (number != null && existing.Contains(number)) { res.Add(new { number, name, erro = "já existe folha com esse número (pulei)" }); continue; }
                    if (!tbs[i].IsActive) tbs[i].Activate();
                    var s = ViewSheet.Create(doc, tbs[i].Id);
                    if (number != null) s.SheetNumber = number;
                    if (name != null) s.Name = name;
                    existing.Add(s.SheetNumber);
                    var errs = new List<string>();
                    if (U.Has(sp, "params"))
                        foreach (var p in sp.GetProperty("params").EnumerateObject())
                        {
                            var par = U.FindParam(s, p.Name, null);
                            string val = p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() : p.Value.ToString();
                            if (par == null) errs.Add($"sem parâmetro '{p.Name}'");
                            else if (par.IsReadOnly) errs.Add($"'{p.Name}' somente leitura");
                            else if (!U.SetValue(par, val)) errs.Add($"valor recusado em '{p.Name}'");
                        }
                    res.Add(new { sheet_id = s.Id.Value, number = s.SheetNumber, name = s.Name, titleblock = FamType(tbs[i]), errors = errs.Count > 0 ? errs : null });
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        // ================= vistas =================

        private static object CreateViews(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            if (!U.Has(a, "views")) throw new ArgumentException("Informe views=[{kind, ...}].");
            var specs = a.GetProperty("views").EnumerateArray().ToList();

            var (rows, warnings, rolled) = U.SafeTxn(doc, "criar vistas", dry, () =>
            {
                var res = new List<object>();
                foreach (var sp in specs)
                {
                    string kind = (U.Str(sp, "kind") ?? "").ToLowerInvariant();
                    try
                    {
                        View v = kind switch
                        {
                            "floor_plan" or "planta" => ViewPlan.Create(doc, Vft(doc, ViewFamily.FloorPlan, U.Str(sp, "view_type")).Id, LevelByKey(doc, KeyOf(sp, "level") ?? throw new ArgumentException("level obrigatório")).Id),
                            "ceiling_plan" or "forro" => ViewPlan.Create(doc, Vft(doc, ViewFamily.CeilingPlan, U.Str(sp, "view_type")).Id, LevelByKey(doc, KeyOf(sp, "level") ?? throw new ArgumentException("level obrigatório")).Id),
                            "duplicate" or "duplicar" => Duplicate(doc, sp),
                            "section" or "corte" => Section(doc, sp),
                            "elevation" or "elevacao" or "elevação" => Elevation(doc, sp),
                            "drafting" or "desenho" => ViewDrafting.Create(doc, Vft(doc, ViewFamily.Drafting, U.Str(sp, "view_type")).Id),
                            _ => throw new ArgumentException("kind deve ser floor_plan | ceiling_plan | duplicate | section | elevation | drafting")
                        };
                        var errs = ApplyViewProps(doc, v, sp);
                        res.Add(new
                        {
                            view_id = v.Id.Value, name = v.Name, type = v.ViewType.ToString(), scale = v.Scale, template = TplName(doc, v),
                            level = (v as ViewPlan)?.GenLevel?.Name,
                            looks_toward = v.ViewType is ViewType.Section or ViewType.Elevation ? P2(v.ViewDirection.Negate()) : null,
                            errors = errs.Count > 0 ? errs : null
                        });
                    }
                    catch (Exception ex) when (ex is ArgumentException or Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
                    {
                        res.Add(new { kind, name = U.Str(sp, "name"), erro = ex.Message });
                    }
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        private static View Duplicate(Document doc, JsonElement sp)
        {
            var src = ViewByKey(doc, KeyOf(sp, "source") ?? throw new ArgumentException("source (id ou nome da vista) obrigatório"));
            var mode = (U.Str(sp, "mode") ?? "independent").ToLowerInvariant() switch
            {
                "with_detailing" or "com_detalhes" => ViewDuplicateOption.WithDetailing,
                "dependent" or "dependente" => ViewDuplicateOption.AsDependent,
                _ => ViewDuplicateOption.Duplicate
            };
            if (!src.CanViewBeDuplicated(mode)) throw new ArgumentException($"A vista '{src.Name}' não pode ser duplicada no modo {mode}.");
            return doc.GetElement(src.Duplicate(mode)) as View;
        }

        private static View Section(Document doc, JsonElement sp)
        {
            if (!U.Has(sp, "p1") || !U.Has(sp, "p2")) throw new ArgumentException("Corte: informe p1 e p2 [x,y] em metros (linha do corte).");
            XYZ p1 = U.Pt2(sp.GetProperty("p1")), p2 = U.Pt2(sp.GetProperty("p2"));
            double zMin = U.Ft(U.Num(sp, "z_min", -1)), zMax = U.Ft(U.Num(sp, "z_max", 30));
            double depth = U.Ft(U.Num(sp, "depth", 10));
            var dir = new XYZ(p2.X - p1.X, p2.Y - p1.Y, 0);
            if (dir.GetLength() < 1e-6) throw new ArgumentException("p1 e p2 iguais.");
            dir = dir.Normalize();
            if (U.Bool(sp, "flip")) dir = dir.Negate();
            var up = XYZ.BasisZ;
            var viewDir = dir.CrossProduct(up); // aponta para quem olha; a vista olha para -viewDir
            var mid = (p1 + p2) / 2;
            var t = Transform.Identity;
            t.Origin = new XYZ(mid.X, mid.Y, 0);
            t.BasisX = dir; t.BasisY = up; t.BasisZ = viewDir;
            double half = p1.DistanceTo(new XYZ(p2.X, p2.Y, p1.Z)) / 2;
            var box = new BoundingBoxXYZ { Transform = t, Min = new XYZ(-half, zMin, -depth), Max = new XYZ(half, zMax, 0) };
            return ViewSection.CreateSection(doc, Vft(doc, ViewFamily.Section, U.Str(sp, "view_type")).Id, box);
        }

        private static View Elevation(Document doc, JsonElement sp)
        {
            if (!U.Has(sp, "point") || !U.Has(sp, "look")) throw new ArgumentException("Elevação: informe point [x,y] (posição do marcador) e look [dx,dy] (para onde a câmera olha).");
            var plan = ViewByKey(doc, KeyOf(sp, "plan_view") ?? throw new ArgumentException("plan_view (planta onde o marcador fica) obrigatório")) as ViewPlan
                ?? throw new ArgumentException("plan_view precisa ser uma planta.");
            var pt = U.Pt2(sp.GetProperty("point"));
            var lk = sp.GetProperty("look");
            var look = new XYZ(lk[0].GetDouble(), lk[1].GetDouble(), 0).Normalize();
            int scale = (int)U.Num(sp, "scale", 50);
            var marker = ElevationMarker.CreateElevationMarker(doc, Vft(doc, ViewFamily.Elevation, U.Str(sp, "view_type")).Id, pt, scale);
            ViewSection best = null; double bestDot = -2;
            for (int i = 0; i < 4; i++)
            {
                if (!marker.IsAvailableIndex(i)) continue;
                var v = marker.CreateElevation(doc, plan.Id, i);
                double d = v.ViewDirection.Negate().DotProduct(look);
                if (d > bestDot) { if (best != null) doc.Delete(best.Id); best = v; bestDot = d; }
                else doc.Delete(v.Id);
            }
            if (best == null) throw new InvalidOperationException("Não consegui criar a elevação.");
            return best;
        }

        /// <summary>Nome, escala, modelo, nível de detalhe, recorte e parâmetros. Devolve erros não fatais.</summary>
        private static List<string> ApplyViewProps(Document doc, View v, JsonElement sp)
        {
            var errs = new List<string>();
            if (U.Str(sp, "name") is string nm)
            {
                try { v.Name = nm; } catch (Exception ex) { errs.Add($"nome '{nm}': {ex.Message}"); }
            }
            if (U.Has(sp, "find") && U.Str(sp, "find") is string f)
            {
                try { v.Name = v.Name.Replace(f, U.Str(sp, "replace") ?? ""); } catch (Exception ex) { errs.Add($"renomear: {ex.Message}"); }
            }
            if (U.Has(sp, "template"))
            {
                string tk = U.Str(sp, "template");
                if (string.IsNullOrEmpty(tk) || tk == "0" || tk.Equals("nenhum", StringComparison.OrdinalIgnoreCase)) v.ViewTemplateId = ElementId.InvalidElementId;
                else
                {
                    var tpl = Template(doc, tk);
                    if (!v.IsValidViewTemplate(tpl.Id)) errs.Add($"modelo '{tpl.Name}' ({tpl.ViewType}) não serve para vista {v.ViewType}");
                    else v.ViewTemplateId = tpl.Id;
                }
            }
            if (U.Has(sp, "scale"))
            {
                try { v.Scale = (int)U.Num(sp, "scale"); } catch (Exception ex) { errs.Add("escala: " + ex.Message + " (o modelo de vista pode estar controlando a escala)"); }
            }
            if (U.Str(sp, "detail_level") is string dl)
            {
                var lvl = dl.ToLowerInvariant() switch { "baixo" or "coarse" => ViewDetailLevel.Coarse, "alto" or "fine" => ViewDetailLevel.Fine, _ => ViewDetailLevel.Medium };
                try { v.DetailLevel = lvl; } catch (Exception ex) { errs.Add("nível de detalhe: " + ex.Message); }
            }
            if (U.Has(sp, "crop_to_elements")) CropToElements(doc, v, sp.GetProperty("crop_to_elements"), errs);
            if (U.Has(sp, "crop_box"))
            {
                var cb = sp.GetProperty("crop_box");
                try { SetCrop(v, U.Pt2(cb.GetProperty("min")), U.Pt2(cb.GetProperty("max")), 0); } catch (Exception ex) { errs.Add("recorte: " + ex.Message); }
            }
            if (U.Has(sp, "crop_active"))
            {
                try { v.CropBoxActive = U.Bool(sp, "crop_active"); } catch (Exception ex) { errs.Add("recorte ativo: " + ex.Message); }
            }
            if (U.Has(sp, "crop_visible"))
            {
                try { v.CropBoxVisible = U.Bool(sp, "crop_visible"); } catch (Exception ex) { errs.Add("recorte visível: " + ex.Message); }
            }
            if (U.Has(sp, "annotation_crop"))
            {
                var p = v.get_Parameter(BuiltInParameter.VIEWER_ANNOTATION_CROP_ACTIVE);
                if (p == null || p.IsReadOnly) errs.Add("recorte de anotação não editável nessa vista");
                else p.Set(U.Bool(sp, "annotation_crop") ? 1 : 0);
            }
            if (U.Has(sp, "params"))
                foreach (var p in sp.GetProperty("params").EnumerateObject())
                {
                    var par = U.FindParam(v, p.Name, null);
                    string val = p.Value.ValueKind == JsonValueKind.String ? p.Value.GetString() : p.Value.ToString();
                    if (par == null) errs.Add($"sem parâmetro '{p.Name}'");
                    else if (par.IsReadOnly) errs.Add($"'{p.Name}' somente leitura (talvez controlado pelo modelo de vista)");
                    else if (!U.SetValue(par, val)) errs.Add($"valor recusado em '{p.Name}'");
                }
            return errs;
        }

        /// <summary>Recorte da vista (coordenadas de modelo em pés) pelos cantos min/max; mantém a profundidade.</summary>
        private static void SetCrop(View v, XYZ min, XYZ max, double marginFt)
        {
            var cb = v.CropBox;
            var inv = cb.Transform.Inverse;
            double x0 = double.MaxValue, y0 = double.MaxValue, x1 = double.MinValue, y1 = double.MinValue;
            foreach (var x in new[] { min.X, max.X })
                foreach (var y in new[] { min.Y, max.Y })
                    foreach (var z in new[] { min.Z, max.Z })
                    {
                        var q = inv.OfPoint(new XYZ(x, y, z));
                        x0 = Math.Min(x0, q.X); y0 = Math.Min(y0, q.Y); x1 = Math.Max(x1, q.X); y1 = Math.Max(y1, q.Y);
                    }
            cb.Min = new XYZ(x0 - marginFt, y0 - marginFt, cb.Min.Z);
            cb.Max = new XYZ(x1 + marginFt, y1 + marginFt, cb.Max.Z);
            v.CropBoxActive = true;
            v.CropBox = cb;
        }

        private static void CropToElements(Document doc, View v, JsonElement c, List<string> errs)
        {
            double margin = U.Ft(U.Num(c, "margin", 1.0));
            var elems = new List<Element>();
            var ids = U.Ids(c, "element_ids", false);
            if (ids != null) elems.AddRange(ids.Select(doc.GetElement).Where(e => e != null));
            var cats = U.StrList(c, "categories");
            if (ids == null && cats.Count == 0) cats = new List<string> { "OST_Walls", "OST_Floors", "OST_Columns", "OST_StructuralColumns", "OST_Roofs" };
            foreach (var cat in cats)
                elems.AddRange(new FilteredElementCollector(doc, v.Id).OfCategoryId(U.ResolveCategory(doc, cat)).WhereElementIsNotElementType().ToElements());
            BoundingBoxXYZ acc = null;
            foreach (var e in elems)
            {
                var b = e.get_BoundingBox(null);
                if (b == null) continue;
                var t = b.Transform;
                var p0 = t.OfPoint(b.Min); var p1 = t.OfPoint(b.Max);
                var lo = new XYZ(Math.Min(p0.X, p1.X), Math.Min(p0.Y, p1.Y), Math.Min(p0.Z, p1.Z));
                var hi = new XYZ(Math.Max(p0.X, p1.X), Math.Max(p0.Y, p1.Y), Math.Max(p0.Z, p1.Z));
                if (acc == null) acc = new BoundingBoxXYZ { Min = lo, Max = hi };
                else
                {
                    acc.Min = new XYZ(Math.Min(acc.Min.X, lo.X), Math.Min(acc.Min.Y, lo.Y), Math.Min(acc.Min.Z, lo.Z));
                    acc.Max = new XYZ(Math.Max(acc.Max.X, hi.X), Math.Max(acc.Max.Y, hi.Y), Math.Max(acc.Max.Z, hi.Z));
                }
            }
            if (acc == null) { errs.Add("recorte: nenhum elemento encontrado para ajustar o recorte"); return; }
            try { SetCrop(v, acc.Min, acc.Max, margin); } catch (Exception ex) { errs.Add("recorte: " + ex.Message); }
        }

        private static object SetViews(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            var views = U.Ids(a, "view_ids").Select(i => doc.GetElement(i) as View ?? throw new ArgumentException($"{i.Value} não é vista.")).ToList();
            var (rows, warnings, rolled) = U.SafeTxn(doc, "configurar vistas", dry, () =>
            {
                var res = new List<object>();
                foreach (var v in views)
                {
                    string n0 = v.Name; int s0 = v.Scale; string t0 = TplName(doc, v);
                    var errs = ApplyViewProps(doc, v, a);
                    res.Add(new
                    {
                        view_id = v.Id.Value,
                        name = n0 == v.Name ? n0 : $"{n0} → {v.Name}",
                        scale = s0 == v.Scale ? (object)s0 : $"{s0} → {v.Scale}",
                        template = t0 == TplName(doc, v) ? t0 : $"{t0 ?? "-"} → {TplName(doc, v) ?? "-"}",
                        crop = v.CropBoxActive ? new { min = P2(v.CropBox.Transform.OfPoint(v.CropBox.Min)), max = P2(v.CropBox.Transform.OfPoint(v.CropBox.Max)) } : null,
                        errors = errs.Count > 0 ? errs : null
                    });
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        // ================= viewports =================

        private static XYZ SheetPoint(Document doc, ViewSheet s, JsonElement sp)
        {
            if (U.Has(sp, "x") && U.Has(sp, "y")) return new XYZ(U.Ft(U.Num(sp, "x")), U.Ft(U.Num(sp, "y")), 0);
            var tb = new FilteredElementCollector(doc, s.Id).OfCategory(BuiltInCategory.OST_TitleBlocks).FirstElement();
            var bb = tb?.get_BoundingBox(s);
            if (bb == null) return XYZ.Zero;
            // centro da área útil: desconta uma faixa à direita para o carimbo (padrão 0,20 m)
            double reserve = U.Ft(U.Num(sp, "reserve_right", 0.20));
            return new XYZ((bb.Min.X + bb.Max.X - reserve) / 2, (bb.Min.Y + bb.Max.Y) / 2, 0);
        }

        private static object PlaceViews(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            if (!U.Has(a, "placements")) throw new ArgumentException("Informe placements=[{sheet_id, view_id, x?, y?, viewport_type?}].");
            string defVpType = U.Str(a, "viewport_type");
            var specs = a.GetProperty("placements").EnumerateArray().ToList();

            var (rows, warnings, rolled) = U.SafeTxn(doc, "colocar vistas", dry, () =>
            {
                var res = new List<object>();
                foreach (var sp in specs)
                {
                    try
                    {
                        var s = (U.Get(doc, U.Id(sp, "sheet_id")) as ViewSheet) ?? throw new ArgumentException("sheet_id não é folha.");
                        var v = ViewByKey(doc, KeyOf(sp, "view_id") ?? KeyOf(sp, "view") ?? throw new ArgumentException("view_id obrigatório"));
                        var pt = SheetPoint(doc, s, sp);
                        if (v is ViewSchedule vs)
                        {
                            var inst = ScheduleSheetInstance.Create(doc, s.Id, vs.Id, pt);
                            res.Add(new { sheet = s.SheetNumber, view = v.Name, schedule_instance_id = inst.Id.Value, point = P2(pt) });
                            continue;
                        }
                        if (!Viewport.CanAddViewToSheet(doc, s.Id, v.Id))
                        {
                            var already = new FilteredElementCollector(doc).OfClass(typeof(ViewSheet)).Cast<ViewSheet>().FirstOrDefault(x => x.GetAllPlacedViews().Contains(v.Id));
                            res.Add(new { sheet = s.SheetNumber, view = v.Name, erro = already != null ? $"vista já está na folha {already.SheetNumber} (duplique a vista)" : "o Revit não deixa colocar essa vista nessa folha" });
                            continue;
                        }
                        var vp = Viewport.Create(doc, s.Id, v.Id, pt);
                        string vpt = U.Str(sp, "viewport_type") ?? defVpType;
                        string err = null;
                        if (vpt != null)
                        {
                            var t = vp.GetValidTypes().Select(doc.GetElement).FirstOrDefault(x => string.Equals(x.Name, vpt, StringComparison.OrdinalIgnoreCase) || x.Id.Value.ToString() == vpt);
                            if (t == null) err = $"tipo de viewport '{vpt}' não existe";
                            else vp.ChangeTypeId(t.Id);
                        }
                        doc.Regenerate();
                        var o = vp.GetBoxOutline();
                        res.Add(new
                        {
                            sheet = s.SheetNumber, view = v.Name, viewport_id = vp.Id.Value, viewport_type = doc.GetElement(vp.GetTypeId())?.Name,
                            center = P2(vp.GetBoxCenter()), size = new[] { U.M(o.MaximumPoint.X - o.MinimumPoint.X), U.M(o.MaximumPoint.Y - o.MinimumPoint.Y) }, errors = err
                        });
                    }
                    catch (Exception ex) when (ex is ArgumentException or Autodesk.Revit.Exceptions.ApplicationException or InvalidOperationException)
                    {
                        res.Add(new { sheet_id = U.Str(sp, "sheet_id"), view = U.Str(sp, "view_id") ?? U.Str(sp, "view"), erro = ex.Message });
                    }
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        private static object SetViewports(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            if (!U.Has(a, "changes")) throw new ArgumentException("Informe changes=[{viewport_id, x?, y?, viewport_type?, delete?}].");
            var specs = a.GetProperty("changes").EnumerateArray().ToList();
            var (rows, warnings, rolled) = U.SafeTxn(doc, "ajustar viewports", dry, () =>
            {
                var res = new List<object>();
                foreach (var sp in specs)
                {
                    var e = U.Get(doc, U.Id(sp, "viewport_id"));
                    if (U.Bool(sp, "delete")) { string nm = e.Name; doc.Delete(e.Id); res.Add(new { id = e.Id.Value, removido = nm }); continue; }
                    string err = null;
                    if (e is Viewport vp)
                    {
                        if (U.Str(sp, "viewport_type") is string vpt)
                        {
                            var t = vp.GetValidTypes().Select(doc.GetElement).FirstOrDefault(x => string.Equals(x.Name, vpt, StringComparison.OrdinalIgnoreCase) || x.Id.Value.ToString() == vpt);
                            if (t == null) err = $"tipo '{vpt}' não existe"; else vp.ChangeTypeId(t.Id);
                        }
                        if (U.Has(sp, "x") && U.Has(sp, "y")) vp.SetBoxCenter(new XYZ(U.Ft(U.Num(sp, "x")), U.Ft(U.Num(sp, "y")), 0));
                        res.Add(new { viewport_id = vp.Id.Value, center = P2(vp.GetBoxCenter()), type = doc.GetElement(vp.GetTypeId())?.Name, errors = err });
                    }
                    else if (e is ScheduleSheetInstance si)
                    {
                        if (U.Has(sp, "x") && U.Has(sp, "y")) si.Point = new XYZ(U.Ft(U.Num(sp, "x")), U.Ft(U.Num(sp, "y")), 0);
                        res.Add(new { instance_id = si.Id.Value, point = P2(si.Point) });
                    }
                    else res.Add(new { id = e.Id.Value, erro = "não é viewport nem tabela na folha" });
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        // ================= etiquetas =================

        private static object TagElements(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            var views = U.Ids(a, "view_ids").Select(i => doc.GetElement(i) as View ?? throw new ArgumentException($"{i.Value} não é vista.")).ToList();
            var catIds = U.StrList(a, "categories").Select(c => U.ResolveCategory(doc, c)).ToList();
            if (catIds.Count == 0) throw new ArgumentException("Informe categories (ex.: [\"OST_Doors\", \"OST_Windows\", \"OST_Rooms\"]).");
            string tagKey = U.Str(a, "tag_type");
            FamilySymbol tagType = null;
            if (tagKey != null)
            {
                var tagCats = new HashSet<long>();
                foreach (Category c in doc.Settings.Categories) if (c.CategoryType == CategoryType.Annotation && c.IsTagCategory) tagCats.Add(c.Id.Value);
                tagType = MatchType(new FilteredElementCollector(doc).OfClass(typeof(FamilySymbol)).Cast<FamilySymbol>()
                    .Where(f => f.Category != null && tagCats.Contains(f.Category.Id.Value)), tagKey, "Tipo de etiqueta");
            }
            bool leader = U.Bool(a, "leader");
            bool skip = U.Bool(a, "skip_tagged", true);
            var orient = (U.Str(a, "orientation") ?? "horizontal").ToLowerInvariant() == "vertical" ? TagOrientation.Vertical : TagOrientation.Horizontal;
            double offX = 0, offY = 0;
            if (U.Has(a, "offset_mm")) { var o = a.GetProperty("offset_mm"); offX = o[0].GetDouble(); offY = o[1].GetDouble(); }
            bool inGroups = U.Bool(a, "include_group_members", true);
            int max = (int)U.Num(a, "max", 3000);
            var onlyIds = U.Ids(a, "element_ids", false)?.Select(i => i.Value).ToHashSet();

            var (rows, warnings, rolled) = U.SafeTxn(doc, "etiquetar", dry, () =>
            {
                var res = new List<object>();
                int total = 0;
                foreach (var v in views)
                {
                    int made = 0, skipped = 0; var errs = new List<string>();
                    if (tagType != null && !tagType.IsActive) tagType.Activate();
                    // já etiquetados nesta vista
                    var tagged = new HashSet<long>();
                    foreach (var t in new FilteredElementCollector(doc, v.Id).OfClass(typeof(IndependentTag)).Cast<IndependentTag>())
                        foreach (var id in t.GetTaggedLocalElementIds()) tagged.Add(id.Value);
                    foreach (var rt in new FilteredElementCollector(doc, v.Id).OfCategory(BuiltInCategory.OST_RoomTags).WhereElementIsNotElementType().OfType<RoomTag>())
                        if (rt.TaggedLocalRoomId != null) tagged.Add(rt.TaggedLocalRoomId.Value);

                    double scaleFt = v.Scale / 304.8; // mm no papel -> pés no modelo
                    var offset = v.RightDirection * (offX * scaleFt) + v.UpDirection * (offY * scaleFt);

                    foreach (var cid in catIds)
                    {
                        var elems = new FilteredElementCollector(doc, v.Id).OfCategoryId(cid).WhereElementIsNotElementType().ToElements();
                        foreach (var e in elems)
                        {
                            if (total >= max) break;
                            if (onlyIds != null && !onlyIds.Contains(e.Id.Value)) continue;
                            if (!inGroups && e.GroupId != ElementId.InvalidElementId) continue;
                            if (skip && tagged.Contains(e.Id.Value)) { skipped++; continue; }
                            try
                            {
                                if (e is Room room)
                                {
                                    if (room.Area <= 0 || room.Location is not LocationPoint lp) { errs.Add($"ambiente {e.Id.Value} não colocado/fechado"); continue; }
                                    var p = lp.Point + offset;
                                    var tag = doc.Create.NewRoomTag(new LinkElementId(room.Id), new UV(p.X, p.Y), v.Id);
                                    if (tag == null) { errs.Add($"ambiente {e.Id.Value}: o Revit não criou a etiqueta (vista de corte/elevação?)"); continue; }
                                    if (tagType != null && tag.GetTypeId() != tagType.Id) tag.ChangeTypeId(tagType.Id);
                                }
                                else
                                {
                                    var bb = e.get_BoundingBox(v) ?? e.get_BoundingBox(null);
                                    if (bb == null) { errs.Add($"{e.Id.Value}: sem caixa"); continue; }
                                    var c = (bb.Transform.OfPoint(bb.Min) + bb.Transform.OfPoint(bb.Max)) / 2 + offset;
                                    var r = new Reference(e);
                                    if (tagType != null) IndependentTag.Create(doc, tagType.Id, v.Id, r, leader, orient, c);
                                    else IndependentTag.Create(doc, v.Id, r, leader, TagMode.TM_ADDBY_CATEGORY, orient, c);
                                }
                                made++; total++;
                                tagged.Add(e.Id.Value);
                            }
                            catch (Exception ex) { errs.Add($"{e.Category?.Name} {e.Id.Value}: {ex.Message}"); }
                        }
                    }
                    res.Add(new { view_id = v.Id.Value, view = v.Name, criadas = made, ja_tinham = skipped, errors = errs.Count > 0 ? errs.Distinct().Take(15).ToList() : null, total_erros = errs.Count });
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        // ================= famílias / cópia entre arquivos =================

        private class LoadOpts : IFamilyLoadOptions
        {
            private readonly bool _ow;
            public LoadOpts(bool ow) { _ow = ow; }
            public bool OnFamilyFound(bool familyInUse, out bool overwriteParameterValues) { overwriteParameterValues = _ow; return _ow; }
            public bool OnSharedFamilyFound(Family sharedFamily, bool familyInUse, out FamilySource source, out bool overwriteParameterValues)
            { source = FamilySource.Family; overwriteParameterValues = _ow; return _ow; }
        }

        private static object LoadFamilyFile(Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            var paths = U.StrList(a, "paths");
            if (paths.Count == 0 && U.Str(a, "path") is string one) paths.Add(one);
            if (paths.Count == 0) throw new ArgumentException("Informe path ou paths (.rfa no PC).");
            bool ow = U.Bool(a, "overwrite");
            var (rows, warnings, rolled) = U.SafeTxn(doc, "carregar famílias", dry, () =>
            {
                var res = new List<object>();
                foreach (var p in paths)
                {
                    if (!File.Exists(p)) { res.Add(new { path = p, erro = "arquivo não encontrado" }); continue; }
                    bool ok = doc.LoadFamily(p, new LoadOpts(ow), out Family fam);
                    if (fam == null)
                    {
                        string nm = Path.GetFileNameWithoutExtension(p);
                        fam = new FilteredElementCollector(doc).OfClass(typeof(Family)).Cast<Family>().FirstOrDefault(f => f.Name == nm);
                        res.Add(new { path = p, carregada = false, motivo = fam != null ? "já existia no projeto (use overwrite=true para recarregar)" : "o Revit não carregou", family = fam?.Name });
                        continue;
                    }
                    res.Add(new
                    {
                        path = p, carregada = ok, family = fam.Name, category = fam.FamilyCategory?.Name,
                        types = fam.GetFamilySymbolIds().Select(i => new { id = i.Value, name = doc.GetElement(i)?.Name }).ToList()
                    });
                }
                return res;
            });
            return Res(dry, rolled, rows, warnings);
        }

        private class UseDestTypes : IDuplicateTypeNamesHandler
        {
            public DuplicateTypeAction OnDuplicateTypeNamesFound(DuplicateTypeNamesHandlerArgs args) => DuplicateTypeAction.UseDestinationTypes;
        }

        private static object CopyFromDocument(UIApplication app, Document doc, JsonElement a)
        {
            bool dry = U.Bool(a, "dry_run");
            string title = U.Str(a, "document") ?? throw new ArgumentException("Informe document (título do arquivo aberto de origem).");
            var src = app.Application.Documents.Cast<Document>().FirstOrDefault(d => d.Title.IndexOf(title, StringComparison.OrdinalIgnoreCase) >= 0 && !d.Equals(doc))
                ?? throw new ArgumentException("Arquivo de origem não está aberto. Abertos: " + string.Join(" | ", app.Application.Documents.Cast<Document>().Select(d => d.Title)));
            var ids = U.Ids(a, "element_ids");
            var (rows, warnings, rolled) = U.SafeTxn(doc, "copiar de " + src.Title, dry, () =>
            {
                var opt = new CopyPasteOptions();
                opt.SetDuplicateTypeNamesHandler(new UseDestTypes());
                var outIds = ElementTransformUtils.CopyElements(src, ids, doc, Transform.Identity, opt);
                return outIds.Select(i => doc.GetElement(i)).Where(e => e != null)
                    .Select(e => new { id = e.Id.Value, category = e.Category?.Name, name = FamType(e) }).ToList();
            });
            return Res(dry, rolled, rows, warnings);
        }
    }
}
