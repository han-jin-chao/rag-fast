package com.ecomai.platform.common;

import lombok.Data;

import java.util.List;

@Data
public class PageResult<T> {

    private List<T> records;
    private long total;

    public static <T> PageResult<T> of(List<T> records, long total) {
        PageResult<T> p = new PageResult<>();
        p.records = records;
        p.total = total;
        return p;
    }
}
