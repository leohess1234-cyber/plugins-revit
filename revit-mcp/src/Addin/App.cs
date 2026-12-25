using System.Collections.Concurrent;
using System.Diagnostics;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using Autodesk.Revit.Attributes;
using Autodesk.Revit.DB;
using Autodesk.Revit.UI;

namespace RevitMcp
{
    /// <summary>
    /// Ponte local: abre http://localhost:48884 dentro do Revit.
    /// Cada pedido vira um "Job" que roda na thread do Revit via ExternalEvent.
    /// Pedidos que passam de ~50 s viram "job pendente" (consultar com /job), para não estourar o tempo do Claude.
    /// /status responde mesmo com o Revit travado (lista janelas/diálogos abertos).
    /// </summary>
    [Transaction(TransactionMode.Manual)]
    public class App : IExternalApplication
    {
        public const int Port = 48884;
        public const int SyncWaitSeconds = 50;

        internal static RequestHandler Handler;
        internal static ExternalEvent Event;
        internal static readonly ConcurrentDictionary<string, Job> Jobs = new ConcurrentDictionary<string, Job>();
        internal static DateTime LastExecute = DateTime.MinValue;
        private HttpListener _listener;

        internal static readonly JsonSerializerOptions Json = new JsonSerializerOptions
        {
            Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
            WriteIndented = false,
            DefaultIgnoreCondition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull
        };

        public Result OnStartup(UIControlledApplication application)
        {
            Handler = new RequestHandler();
            Event = ExternalEvent.Create(Handler);

            try
            {
                _listener = new HttpListener();
                _listener.Prefixes.Add($"http://localhost:{Port}/");
                _listener.Start();
                Task.Run(ListenLoop);
            }
            catch (Exception ex)
            {
                TaskDialog.Show("Revit MCP",
                    $"Não consegui abrir a porta {Port} para o Claude.\n\n{ex.Message}\n\n" +
                    "Se houver outra sessão do Revit aberta, só a primeira fica conectada.");
            }
            return Result.Succeeded;
        }

        public Result OnShutdown(UIControlledApplication application)
        {
            try { _listener?.Stop(); _listener?.Close(); } catch { }
            Event?.Dispose();
            return Result.Succeeded;
        }

        private async Task ListenLoop()
        {
            while (_listener != null && _listener.IsListening)
            {
                HttpListenerContext ctx;
                try { ctx = await _listener.GetContextAsync(); }
                catch { break; }
                _ = Task.Run(() => HandleContext(ctx));
            }
        }

        private static object JobPayload(Job job)
        {
            if (job.Tcs.Task.IsFaulted)
            {
                var ex = job.Tcs.Task.Exception?.InnerException ?? job.Tcs.Task.Exception;
                return new { ok = false, error = ex?.Message };
            }
            return new { ok = true, result = job.Tcs.Task.Result };
        }

        private static object Pending(Job job) => new
        {
            ok = true,
            result = new
            {
                pending = true,
                job_id = job.Id,
                tool = job.Tool,
                started = job.Started,
                running_seconds = job.Started ? (int)(DateTime.Now - job.StartedAt).TotalSeconds : 0,
                message = job.Started
                    ? "Ainda rodando no Revit. Consulte com job_status(job_id) daqui a pouco."
                    : "O Revit ainda não começou este pedido: provavelmente há uma janela/diálogo aberto ou um comando em andamento. Use revit_status para ver. Para desistir: job_status(job_id, cancel=true)."
            }
        };

        private static void CleanupJobs()
        {
            foreach (var kv in Jobs)
                if ((DateTime.Now - kv.Value.Created).TotalHours > 2) Jobs.TryRemove(kv.Key, out _);
        }

        private static async Task HandleContext(HttpListenerContext ctx)
        {
            int status = 200;
            object payload;
            try
            {
                string path = ctx.Request.Url?.AbsolutePath ?? "/";
                string recusa = RequestGuard.Check(ctx.Request);
                if (recusa != null)
                {
                    status = 403;
                    payload = new { ok = false, error = recusa };
                }
                else if (path == "/ping")
                {
                    payload = new { ok = true, app = "Revit MCP", port = Port };
                }
                else if (path == "/status")
                {
                    payload = new { ok = true, result = await Status() };
                }
                else if (path == "/job")
                {
                    string id = ctx.Request.QueryString["id"];
                    bool cancel = ctx.Request.QueryString["cancel"] == "1";
                    if (id == null || !Jobs.TryGetValue(id, out var job))
                        payload = new { ok = false, error = "job_id desconhecido (já foi entregue ou o Revit foi reiniciado)." };
                    else if (job.Tcs.Task.IsCompleted)
                    {
                        Jobs.TryRemove(id, out _);
                        payload = JobPayload(job);
                    }
                    else if (cancel && !job.Started)
                    {
                        job.Cancelled = true;
                        Jobs.TryRemove(id, out _);
                        payload = new { ok = true, result = new { cancelled = true, job_id = id, note = "Pedido cancelado antes de rodar. Nada foi feito." } };
                    }
                    else if (cancel)
                        payload = new { ok = false, error = "O pedido já começou a rodar no Revit e não pode ser cancelado. Espere terminar." };
                    else payload = Pending(job);
                }
                else if (path == "/call" && ctx.Request.HttpMethod == "POST")
                {
                    string body;
                    using (var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8))
                        body = await reader.ReadToEndAsync();

                    using var doc = JsonDocument.Parse(body);
                    string tool = doc.RootElement.GetProperty("tool").GetString();
                    JsonElement args = doc.RootElement.TryGetProperty("args", out var a)
                        ? a.Clone()
                        : JsonDocument.Parse("{}").RootElement.Clone();

                    CleanupJobs();
                    var job = new Job(tool, args);
                    Handler.Enqueue(job);
                    Event.Raise();

                    var finished = await Task.WhenAny(job.Tcs.Task, Task.Delay(TimeSpan.FromSeconds(SyncWaitSeconds)));
                    if (finished != job.Tcs.Task)
                    {
                        Jobs[job.Id] = job;
                        payload = Pending(job);
                    }
                    else payload = JobPayload(job);
                }
                else
                {
                    status = 404;
                    payload = new { ok = false, error = "Rota inexistente. Use POST /call, GET /status, GET /job?id= ou GET /ping." };
                }
            }
            catch (Exception ex)
            {
                status = 500;
                payload = new { ok = false, error = ex.Message };
            }

            try
            {
                byte[] bytes = Encoding.UTF8.GetBytes(JsonSerializer.Serialize(payload, Json));
                ctx.Response.StatusCode = status;
                ctx.Response.ContentType = "application/json; charset=utf-8";
                ctx.Response.ContentLength64 = bytes.Length;
                await ctx.Response.OutputStream.WriteAsync(bytes);
                ctx.Response.Close();
            }
            catch { }
        }

        // ---------- status (roda fora da thread do Revit) ----------

        private static async Task<object> Status()
        {
            var probe = new Job("__probe", JsonDocument.Parse("{}").RootElement.Clone());
            Handler.Enqueue(probe);
            Event.Raise();
            var done = await Task.WhenAny(probe.Tcs.Task, Task.Delay(TimeSpan.FromSeconds(4)));
            bool responsive = done == probe.Tcs.Task && probe.Tcs.Task.IsCompletedSuccessfully;
            if (!responsive) probe.Cancelled = true;

            var windows = Win.OpenWindows();
            var running = Jobs.Values.Where(j => j.Started && !j.Tcs.Task.IsCompleted).Select(j => new { j.Id, j.Tool, seconds = (int)(DateTime.Now - j.StartedAt).TotalSeconds }).ToList();
            var queued = Jobs.Values.Where(j => !j.Started && !j.Cancelled).Select(j => new { j.Id, j.Tool, waiting_s = (int)(DateTime.Now - j.Created).TotalSeconds }).ToList();
            return new
            {
                revit_responsive = responsive,
                model = responsive ? probe.Tcs.Task.Result : null,
                running_jobs = running,
                queued_jobs = queued,
                last_activity_s = LastExecute == DateTime.MinValue ? (int?)null : (int)(DateTime.Now - LastExecute).TotalSeconds,
                dialogs = windows.Where(w => w.dialog).Select(w => w.title).ToList(),
                other_windows = windows.Where(w => !w.dialog).Select(w => w.title).ToList(),
                hint = responsive
                    ? "Revit livre para receber comandos."
                    : "O Revit não está aceitando comandos externos agora. Causas comuns: diálogo aberto (veja 'dialogs'), comando em andamento, modo Editar grupo/esboço com campo ativo. Peça ao usuário para fechar o diálogo ou apertar Esc."
            };
        }
    }

    internal static class Win
    {
        private delegate bool EnumProc(IntPtr hWnd, IntPtr lParam);
        [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc cb, IntPtr lParam);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr hWnd, StringBuilder s, int max);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr hWnd, StringBuilder s, int max);
        [DllImport("user32.dll")] private static extern bool IsWindowEnabled(IntPtr hWnd);

        public static List<(string title, bool dialog)> OpenWindows()
        {
            var res = new List<(string, bool)>();
            try
            {
                var me = Process.GetCurrentProcess();
                uint pid = (uint)me.Id;
                IntPtr main = me.MainWindowHandle;
                bool mainDisabled = main != IntPtr.Zero && !IsWindowEnabled(main); // janela principal desabilitada = diálogo modal aberto
                EnumWindows((h, _) =>
                {
                    GetWindowThreadProcessId(h, out uint p);
                    if (p != pid || h == main || !IsWindowVisible(h)) return true;
                    var t = new StringBuilder(256); GetWindowText(h, t, 256);
                    var c = new StringBuilder(128); GetClassName(h, c, 128);
                    string title = t.ToString();
                    if (string.IsNullOrWhiteSpace(title)) return true;
                    bool dialog = c.ToString() == "#32770" || (mainDisabled && IsWindowEnabled(h));
                    res.Add((title, dialog));
                    return true;
                }, IntPtr.Zero);
                if (mainDisabled && !res.Any(r => r.Item2)) res.Add(("(janela modal sem título — a janela principal do Revit está bloqueada)", true));
            }
            catch { }
            return res;
        }
    }

    internal class Job
    {
        public string Id { get; } = Guid.NewGuid().ToString("N").Substring(0, 8);
        public string Tool { get; }
        public JsonElement Args { get; }
        public DateTime Created { get; } = DateTime.Now;
        public volatile bool Started;
        public volatile bool Cancelled;
        public DateTime StartedAt;
        public TaskCompletionSource<object> Tcs { get; } =
            new TaskCompletionSource<object>(TaskCreationOptions.RunContinuationsAsynchronously);

        public Job(string tool, JsonElement args) { Tool = tool; Args = args; }
    }

    internal class RequestHandler : IExternalEventHandler
    {
        private readonly ConcurrentQueue<Job> _queue = new ConcurrentQueue<Job>();

        public void Enqueue(Job job) => _queue.Enqueue(job);

        public void Execute(UIApplication app)
        {
            App.LastExecute = DateTime.Now;
            while (_queue.TryDequeue(out var job))
            {
                if (job.Cancelled) { job.Tcs.TrySetCanceled(); continue; }
                job.Started = true;
                job.StartedAt = DateTime.Now;
                try
                {
                    if (job.Tool == "__probe")
                    {
                        var d = app.ActiveUIDocument?.Document;
                        job.Tcs.SetResult(new
                        {
                            title = d?.Title,
                            active_view = d?.ActiveView?.Name,
                            open_documents = app.Application.Documents.Size,
                            modifiable = d?.IsModifiable,
                            read_only = d?.IsReadOnly
                        });
                    }
                    else job.Tcs.SetResult(Tools.Run(app, job.Tool, job.Args));
                }
                catch (Exception ex) { job.Tcs.SetException(ex); }
                App.LastExecute = DateTime.Now;
            }
        }

        public string GetName() => "Revit MCP";
    }
}
