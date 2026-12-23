package com.ecomai.platform.chat.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.ecomai.platform.chat.entity.ChatMessage;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface ChatMessageMapper extends BaseMapper<ChatMessage> {
}
