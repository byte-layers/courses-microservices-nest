import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { register } from '@hopla/registry';
import { PricingModule } from './pricing.module.js';

const host = process.env.PRICING_HOST ?? '127.0.0.1';
const port = Number(process.env.PRICING_PORT ?? PORTS.pricing);

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: { host, port },
});
await app.listen();

const deregister = await register('pricing', host, port);
// Ctrl+C : se désinscrire de Consul avant de s'arrêter. Le signal d'arrêt arrive deux fois (du terminal, puis relayé
// par la CLI Nest) : on ne s'arrête qu'une fois.
let stopping = false;
const stop = async () => {
  if (stopping) return;
  stopping = true;
  await deregister();
  await app.close();
  process.exit(0);
};
process.on('SIGINT', stop);
process.on('SIGTERM', stop);
