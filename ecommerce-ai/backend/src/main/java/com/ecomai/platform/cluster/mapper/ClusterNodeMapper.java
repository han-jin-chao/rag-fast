package com.ecomai.platform.cluster.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.ecomai.platform.cluster.entity.ClusterNode;
import org.apache.ibatis.annotations.Mapper;

@Mapper
public interface ClusterNodeMapper extends BaseMapper<ClusterNode> {
}