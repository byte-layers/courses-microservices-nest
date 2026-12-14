import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PricingModule } from './pricing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(PricingModule, {
  transport: Transport.TCP,
  options: {
    host: process.env.PRICING_HOST ?? '127.0.0.1',
    port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
  },
});
await app.listen();
