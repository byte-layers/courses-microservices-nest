import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { RidesService } from './rides.service.js';

@Controller()
export class RidesController {
  constructor(private readonly rides: RidesService) {}

  @MessagePattern(RIDES.request)
  request(@Payload() data: RideRequest): Promise<Ride> {
    return this.rides.request(data);
  }

  @MessagePattern(RIDES.findOne)
  findOne(@Payload() id: string): Ride {
    return this.rides.findOne(id);
  }
}
