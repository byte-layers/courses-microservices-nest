import { Logger } from '@nestjs/common';
import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PricingModule } from './pricing.module.js';

const host = process.env.PRICING_HOST ?? '127.0.0.1';
const port = Number(process.env.PRICING_PORT ?? PORTS.pricing);

// Un microservice Nest : pas de serveur HTTP, il écoute des messages sur un port TCP.
const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: { host, port },
});
await app.listen();
new Logger('pricing').log(`Service pricing à l'écoute en TCP sur ${host}:${port}`);
