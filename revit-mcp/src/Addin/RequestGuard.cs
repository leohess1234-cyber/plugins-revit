using System.Net;

namespace RevitMcp
{
    /// <summary>
    /// Recusa pedidos que vêm de páginas da internet. O add-in só escuta em localhost, mas uma página
    /// aberta no navegador também consegue mandar pedidos pra localhost. O servidor MCP não passa por aqui
    /// como navegador: ele não manda Origin nem Sec-Fetch-Site e sempre usa application/json.
    /// Não protege contra outro programa rodando no mesmo computador.
    /// </summary>
    internal static class RequestGuard
    {
        /// <summary>Motivo da recusa, ou null se o pedido pode seguir.</summary>
        public static string Check(HttpListenerRequest req)
        {
            if (req.Headers["Origin"] != null || req.Headers["Sec-Fetch-Site"] != null)
                return "Pedido recusado: o Revit MCP não aceita chamadas de navegador.";

            // Sem isto, uma página poderia usar text/plain, que o navegador envia sem pedir permissão antes.
            string tipo = (req.ContentType ?? "").Split(';')[0].Trim();
            if (req.HttpMethod == "POST" && !tipo.Equals("application/json", StringComparison.OrdinalIgnoreCase))
                return "Pedido recusado: use Content-Type application/json.";

            return null;
        }
    }
}
