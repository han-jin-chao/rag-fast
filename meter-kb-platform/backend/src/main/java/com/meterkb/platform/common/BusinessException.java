package com.meterkb.platform.common;

import lombok.Getter;

/**
 * 业务异常：service 层主动抛出，全局异常处理器转成统一响应。
 */
@Getter
public class BusinessException extends RuntimeException {

    private final int code;

    public BusinessException(String message) {
        this(400, message);
    }

    public BusinessException(int code, String message) {
        super(message);
        this.code = code;
    }
}
