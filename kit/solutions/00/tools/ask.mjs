// Envoie un message à un service Nest en TCP et affiche sa réponse, comme le ferait un autre service.
// Usage : node tools/ask.mjs <port> <message> '<données JSON>'
// Exemple : node tools/ask.mjs 28712 pricing.estimate '{"distanceKm":8}'
import 'reflect-metadata';
import { ClientProxyFactory, Transport } from '@nestjs/microservices';
import { lastValueFrom, timeout } from 'rxjs';

const [port, pattern, json = 'null'] = process.argv.slice(2);
if (!port || !pattern) {
  console.error("Usage : node tools/ask.mjs <port> <message> '<données JSON>'");
  process.exit(2);
}
const client = ClientProxyFactory.create({ transport: Transport.TCP, options: { host: '127.0.0.1', port: Number(port) } });
try {
  const reply = await lastValueFrom(client.send(pattern, JSON.parse(json)).pipe(timeout(5000)));
  console.log(JSON.stringify(reply));
} catch (err) {
  console.error('Erreur :', JSON.stringify(err?.code ? { code: err.code } : err?.name === 'TimeoutError' ? { error: 'pas de réponse en 5 s' } : err));
  process.exitCode = 1;
} finally {
  await client.close();
}
