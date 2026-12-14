import { NestFactory } from '@nestjs/core';
import { type MicroserviceOptions, Transport } from '@nestjs/microservices';
import { KAFKA } from '@hopla/contracts';
import { InvoicingModule } from './invoicing.module.js';

const app = await NestFactory.createMicroservice<MicroserviceOptions>(InvoicingModule, {
  transport: Transport.KAFKA,
  options: {
    client: { clientId: 'invoicing', brokers: [...KAFKA.brokers] },
    consumer: { groupId: 'invoicing' },
    subscribe: { fromBeginning: true }, // sans position enregistrée, lire le topic depuis le début : la clé primaire évite les doublons
    postfixId: '',
  },
});
app.enableShutdownHooks(); // à l'arrêt (Ctrl+C), quitter le groupe tout de suite
await app.listen();
