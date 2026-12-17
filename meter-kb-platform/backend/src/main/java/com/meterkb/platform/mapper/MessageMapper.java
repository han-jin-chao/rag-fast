package com.meterkb.platform.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.meterkb.platform.entity.ChatMessage;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface MessageMapper extends BaseMapper<ChatMessage> {
}
