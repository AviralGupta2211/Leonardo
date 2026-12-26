        id<MTLCommandBuffer> reducing = nil, resolving = nil;
        [tracing commit];
        if (variant) {
            reducing = [queue commandBuffer];
            require(reducing != nil, "Cannot allocate reduction");
            auto enc = beginKernel(reducing, reduce);
            [enc setBuffer:film offset:0 atIndex:0];
            [enc setBuffer:smallFilm offset:0 atIndex:1];
            [enc setBytes:&settings length:sizeof(settings) atIndex:2];
            [enc setBuffer:errorFlag offset:0 atIndex:3];
            [enc dispatchThreads:MTLSizeMake(w/2,h/2,1) threadsPerThreadgroup:group];
            [enc endEncoding];
            [reducing commit];
        }

        // Interop uses the original queue. OIDN is synchronous and reads the
        // preceding dispatch there. The final wait also covers the resolve.
        denoiser.execute();
        if (variant) {
            resolving = [queue commandBuffer];
            require(resolving != nil, "Cannot allocate resolve");
            auto enc = beginKernel(resolving, resolve);
            [enc setBuffer:film offset:0 atIndex:0];
            [enc setBuffer:smallFilm offset:0 atIndex:1];
            [enc setBuffer:lowFiltered offset:0 atIndex:2];
            [enc setBuffer:filtered offset:0 atIndex:3];
            [enc setBytes:&settings length:sizeof(settings) atIndex:4];
            [enc setBytes:&variant length:sizeof(variant) atIndex:5];
            [enc setBuffer:errorFlag offset:0 atIndex:6];
            [enc dispatchThreads:grid threadsPerThreadgroup:group];
            [enc endEncoding];
            [resolving commit];
        }
        command = [queue commandBuffer];
        require(command != nil, "Cannot allocate display");
