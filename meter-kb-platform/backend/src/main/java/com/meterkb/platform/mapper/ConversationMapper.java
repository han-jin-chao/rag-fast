package com.meterkb.platform.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.meterkb.platform.entity.ChatConversation;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface ConversationMapper extends BaseMapper<ChatConversation> {
}
