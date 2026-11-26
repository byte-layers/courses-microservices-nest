import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { RABBITMQ } from '@hopla/contracts';
import { InvoicingModule } from './invoicing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(InvoicingModule, {
  transport: Transport.RMQ,
  options: {
    urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
    exchange: RABBITMQ.rideEvents,
    exchangeType: 'fanout',
    queue: RABBITMQ.invoicingQueue,
    noAck: false,
    prefetchCount: 1,
  },
});
await app.listen();
