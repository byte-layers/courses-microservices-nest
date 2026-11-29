import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { AnalyticsModule } from './analytics.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(AnalyticsModule, {
  transport: Transport.KAFKA,
  options: {
    client: { clientId: 'analytics', brokers: [...KAFKA.brokers] },
    consumer: { groupId: 'analytics' },
    subscribe: { fromBeginning: true },
    postfixId: '',
  },
});
app.enableShutdownHooks(); // à l'arrêt (Ctrl+C), quitter le groupe tout de suite
await app.listen();
