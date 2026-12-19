import { Logger } from '@nestjs/common';

// Inscription dans Consul et recherche des exemplaires en bonne santé, par son API HTTP.
// Sans CONSUL_URL, Consul n'est pas utilisé : rien à inscrire, et l'adresse fixe de l'appelant sert de réponse.
const CONSUL_URL = process.env.CONSUL_URL;
new Logger('registry').log(CONSUL_URL ? `Consul : ${CONSUL_URL}` : 'sans Consul : adresse fixe');

export interface Instance {
  host: string;
  port: number;
}

async function consul(method: 'GET' | 'PUT', path: string, body?: unknown): Promise<unknown> {
  const res = await fetch(`${CONSUL_URL}${path}`, {
    method,
    headers: body ? { 'content-type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`Consul ${method} ${path} : ${res.status} ${await res.text()}`);
  const text = await res.text();
  return text ? JSON.parse(text) : undefined;
}

// Inscrit un exemplaire, puis envoie son signal de vie toutes les 3 s ; renvoie la fonction qui le désinscrit.
export async function register(name: string, host: string, port: number): Promise<() => Promise<void>> {
  if (!CONSUL_URL) return async () => undefined;

  const id = `${name}-${port}`;
  const checkId = `${id}-ttl`;
  await consul('PUT', '/v1/agent/service/register', {
    ID: id,
    Name: name,
    Address: host,
    Port: port,
    Check: { CheckID: checkId, TTL: '10s', DeregisterCriticalServiceAfter: '1m' },
  });
  const heartbeat = () => consul('PUT', `/v1/agent/check/pass/${checkId}`).catch(() => undefined);
  await heartbeat();
  const timer = setInterval(heartbeat, 3000);
  return async () => {
    clearInterval(timer);
    await consul('PUT', `/v1/agent/service/deregister/${id}`).catch(() => undefined);
  };
}

// Les exemplaires d'un service dont le health check passe ; sans Consul, l'adresse fixe donnée par l'appelant.
export async function resolve(name: string, fixed: Instance): Promise<Instance[]> {
  if (!CONSUL_URL) return [fixed];

  const entries = (await consul('GET', `/v1/health/service/${name}?passing`)) as { Service: { Address: string; Port: number } }[];
  return entries.map((e) => ({ host: e.Service.Address, port: e.Service.Port }));
}
